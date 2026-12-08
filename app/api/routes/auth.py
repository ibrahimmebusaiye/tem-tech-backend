
import html
import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies.auth import (
    MFA_REQUIRED_ROLES,
    get_current_user,
    get_current_user_for_mfa_setup,
    get_current_user_session_for_mfa_setup,
)
from app.core.config import settings
from app.database.session import get_db
from app.models.user import User
from app.models.user_session import UserSession
from app.schemas.auth import (
    AuthenticatedUserResponse,
    CustomerLoginRequest,
    CustomerRegisterRequest,
    CustomerResponse,
    EmailVerificationConfirmRequest,
    EmailVerificationRequest,
    EmailVerificationResponse,
    LoginResponse,
    MFAConfirmRequest,
    MFARecoveryCodesResponse,
    MFASetupResponse,
)
from app.schemas.password_reset import (
    PasswordResetConfirm,
    PasswordResetRequest,
    PasswordResetResponse,
)
from app.schemas.session import UserSessionResponse
from app.services.audit_service import record_audit_event
from app.services.auth_service import (
    authenticate_user,
    get_user_roles,
    register_customer,
)
from app.services.mfa_service import (
    build_otpauth_uri,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    generate_recovery_codes,
    generate_totp_secret,
    matching_totp_step,
    verify_mfa_code,
)
from app.services.notification_service import enqueue_email

logger = logging.getLogger(__name__)

from app.services.email_verification_service import (
    create_verification_code,
    verify_email_code,
)
from app.services.password_reset_service import (
    confirm_password_reset,
    request_password_reset,
)
from app.services.session_service import (
    create_user_session,
    list_active_user_sessions,
    revoke_all_user_sessions,
    revoke_user_session,
    rotate_refresh_token,
)
from app.services.token_service import (
    create_access_token,
    decode_access_token,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def set_refresh_cookie(
    response: Response,
    token: str,
    max_age: int | None = None,
) -> None:
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=token,
        max_age=max_age or settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
        path="/api/v1/auth",
        domain=settings.REFRESH_COOKIE_DOMAIN,
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
        domain=settings.REFRESH_COOKIE_DOMAIN,
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )


def require_trusted_browser_origin(request: Request) -> None:
    origin = request.headers.get("origin")

    if origin is None and settings.APP_ENV in {"development", "test"}:
        return

    if origin not in settings.CORS_ORIGINS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Untrusted browser origin.",
        )


@router.post(
    "/register",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    registration: CustomerRegisterRequest,
    db: Session = Depends(get_db),
):
    try:
        user = register_customer(db, registration)
        return user

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email may already exist.",
        ) from exc

    except RuntimeError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registration is not configured correctly.",
        ) from exc


@router.post(
    "/login",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
)
def login(
    credentials: CustomerLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    require_trusted_browser_origin(request)

    try:
        user = authenticate_user(db, credentials)

        # Lock and reload the user before verifying MFA.
        # This serializes simultaneous login attempts and prevents
        # reuse of the same TOTP or recovery code.
        user = db.scalar(
            select(User)
            .where(User.id == user.id)
            .execution_options(populate_existing=True)
            .with_for_update()
        )

        if (
            user is None
            or not user.is_active
            or not user.is_email_verified
        ):
            raise ValueError("Invalid credentials.")

        roles = get_user_roles(db, user.id)
        privileged = bool(set(roles).intersection(MFA_REQUIRED_ROLES))

        if privileged and user.mfa_enabled:
            if (
                not credentials.mfa_code
                or not verify_mfa_code(user, credentials.mfa_code)
            ):
                raise ValueError("Invalid authenticator code.")

        elif credentials.mfa_code:
            raise ValueError("Invalid authenticator code.")

        user_session, refresh_token = create_user_session(
            db=db,
            user_id=user.id,
        )

        if privileged and user.mfa_enabled:
            user_session.mfa_verified_at = datetime.now(UTC)

        access_token = create_access_token(
            user_id=user.id,
            session_id=user_session.session_id,
            token_jti=user_session.token_jti,
        )

        record_audit_event(
            db,
            actor_user_id=user.id,
            action="auth.login_succeeded",
            entity_type="user_session",
            entity_id=user_session.session_id,
            details={},
        )

        db.commit()
        set_refresh_cookie(response, refresh_token)

        return LoginResponse(
            access_token=access_token,
            token_type="bearer",
            roles=roles,
            mfa_setup_required=privileged and not user.mfa_enabled,
        )

    except ValueError as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    except PermissionError as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication is not configured correctly.",
        ) from exc


@router.post(
    "/refresh",
    response_model=LoginResponse,
)
def refresh_access_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    require_trusted_browser_origin(request)

    raw_refresh_token = request.cookies.get(settings.REFRESH_COOKIE_NAME)

    if not raw_refresh_token:
        clear_refresh_cookie(response)

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session is missing or expired.",
        )

    try:
        user_session, new_refresh_token, reuse_detected = rotate_refresh_token(
            db,
            raw_refresh_token,
        )

        if reuse_detected and user_session is not None:
            record_audit_event(
                db,
                actor_user_id=user_session.user_id,
                action="auth.refresh_token_reuse_detected",
                entity_type="user_session",
                entity_id=user_session.session_id,
                details={},
            )

            db.commit()
            clear_refresh_cookie(response)

            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh session is no longer valid. Please sign in again.",
            )

        if user_session is None or new_refresh_token is None:
            db.rollback()
            clear_refresh_cookie(response)

            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh session is missing or expired.",
            )

        user = db.get(User, user_session.user_id)

        if user is None or not user.is_active or not user.is_email_verified:
            user_session.revoked_at = datetime.now(UTC)
            user_session.refresh_token_hash = None
            user_session.previous_refresh_token_hash = None

            db.commit()
            clear_refresh_cookie(response)

            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Account is unavailable. Please sign in again.",
            )

        access_token = create_access_token(
            user_id=user.id,
            session_id=user_session.session_id,
            token_jti=user_session.token_jti,
        )

        db.commit()

        remaining_seconds = max(
            1,
            int(
                (user_session.refresh_expires_at - datetime.now(UTC)).total_seconds()
            ),
        )

        set_refresh_cookie(
            response,
            new_refresh_token,
            max_age=remaining_seconds,
        )

        refreshed_roles = get_user_roles(db, user.id)

        return LoginResponse(
            access_token=access_token,
            token_type="bearer",
            roles=refreshed_roles,
            mfa_setup_required=(
                bool(set(refreshed_roles).intersection(MFA_REQUIRED_ROLES))
                and not user.mfa_enabled
            ),
        )

    except HTTPException:
        raise

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to refresh the authentication session.",
        ) from exc


@router.get(
    "/me",
    response_model=AuthenticatedUserResponse,
)
def get_authenticated_user(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    roles = get_user_roles(db, current_user.id)

    return AuthenticatedUserResponse(
        id=current_user.id,
        first_name=current_user.first_name,
        last_name=current_user.last_name,
        email=current_user.email,
        phone=current_user.phone,
        is_active=current_user.is_active,
        is_email_verified=current_user.is_email_verified,
        roles=roles,
    )


@router.post(
    "/verify-email/request",
    response_model=EmailVerificationResponse,
)
def request_email_verification(
    request: EmailVerificationRequest,
    db: Session = Depends(get_db),
):
    email = str(request.email).strip().lower()

    generic_message = (
        "If the account exists and needs verification, "
        "verification instructions will be sent."
    )

    user = db.scalar(
        select(User)
        .where(User.email == email)
        .with_for_update()
    )

    # Keep unknown, already-verified and cooldown responses indistinguishable.
    if user is None or user.is_email_verified:
        return EmailVerificationResponse(message=generic_message)

    now = datetime.now(UTC)
    cooldown = timedelta(seconds=60)
    last_sent_at = user.verification_email_sent_at

    if last_sent_at is not None:
        if last_sent_at.tzinfo is None:
            last_sent_at = last_sent_at.replace(tzinfo=UTC)

        if now - last_sent_at < cooldown:
            return EmailVerificationResponse(message=generic_message)

    try:
        code = create_verification_code(db, user)
        safe_code = html.escape(code)

        enqueue_email(
            db,
            user.email,
            "Verify your TEM-TECH account",
            f"Your TEM-TECH account verification code is {code}. It expires in 5 minutes.",
            (
                "<p>Welcome to TEM-TECH Communication.</p>"
                f"<p>Your TEM-TECH email verification code is "
                f"<strong>{safe_code}</strong>.</p>"
                "<p>This code expires in 5 minutes.</p>"
            ),
        )

        user.verification_email_sent_at = now

        record_audit_event(
            db,
            actor_user_id=user.id,
            action="auth.email_verification_requested",
            entity_type="user",
            entity_id=user.id,
            details={},
        )

        db.commit()

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process the verification request.",
        ) from exc

    return EmailVerificationResponse(message=generic_message)


@router.post(
    "/verify-email/confirm",
    response_model=EmailVerificationResponse,
)
def confirm_email_verification(
    request: EmailVerificationConfirmRequest,
    db: Session = Depends(get_db),
):
    email = str(request.email).strip().lower()
    generic_failure = "The verification request could not be completed."

    user = db.scalar(
        select(User)
        .where(User.email == email)
        .with_for_update()
    )

    if user is None or user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=generic_failure,
        )

    try:
        verified = verify_email_code(db, user, request.code)

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process email verification.",
        ) from exc

    if not verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=generic_failure,
        )

    return EmailVerificationResponse(
        message="Email verified successfully."
    )


@router.post(
    "/password-reset/request",
    response_model=PasswordResetResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_password_reset_endpoint(
    payload: PasswordResetRequest,
    db: Session = Depends(get_db),
):
    generic_message = (
        "If an active verified account matches that email, "
        "password reset instructions will be sent."
    )

    try:
        request_password_reset(db, str(payload.email))

    except Exception:  # noqa: BLE001 - preserve generic password-reset response
        db.rollback()
        logger.warning("Password reset request could not be queued.")

    return PasswordResetResponse(message=generic_message)


@router.post(
    "/password-reset/confirm",
    response_model=PasswordResetResponse,
)
def confirm_password_reset_endpoint(
    payload: PasswordResetConfirm,
    db: Session = Depends(get_db),
):
    try:
        reset = confirm_password_reset(
            db,
            payload.token,
            payload.new_password,
        )

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to update the password.",
        ) from exc

    if not reset:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The password reset link is invalid or expired.",
        )

    return PasswordResetResponse(
        message="Password reset successfully. Please sign in again."
    )


logout_bearer_scheme = HTTPBearer(auto_error=False)


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    credentials: HTTPAuthorizationCredentials = Depends(
        logout_bearer_scheme
    ),
    current_user: User = Depends(get_current_user_for_mfa_setup),
    db: Session = Depends(get_db),
):
    require_trusted_browser_origin(request)

    try:
        payload = decode_access_token(credentials.credentials)

        revoked = revoke_user_session(
            db=db,
            session_id=payload["sid"],
            user_id=current_user.id,
        )

        if not revoked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session is already revoked or invalid.",
            )

        record_audit_event(
            db,
            actor_user_id=current_user.id,
            action="auth.logout",
            entity_type="user_session",
            entity_id=payload["sid"],
            details={},
        )

        db.commit()
        clear_refresh_cookie(response)

        return {"message": "Logged out successfully."}

    except HTTPException:
        raise

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to complete logout.",
        ) from exc


@router.get(
    "/sessions",
    response_model=list[UserSessionResponse],
)
def get_active_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_active_user_sessions(db, current_user.id)


@router.post("/logout-all")
def logout_all_sessions(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_trusted_browser_origin(request)

    try:
        count = revoke_all_user_sessions(db, current_user.id)

        record_audit_event(
            db,
            actor_user_id=current_user.id,
            action="auth.logout_all",
            entity_type="user",
            entity_id=current_user.id,
            details={"revoked_sessions": count},
        )

        db.commit()
        clear_refresh_cookie(response)

        return {
            "message": "All active sessions have been revoked.",
            "revoked_sessions": count,
        }

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to revoke active sessions.",
        ) from exc


@router.post(
    "/mfa/setup",
    response_model=MFASetupResponse,
)
def setup_mfa(
    response: Response,
    current_user: User = Depends(get_current_user_for_mfa_setup),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"

    roles = set(get_user_roles(db, current_user.id))

    if not roles.intersection(MFA_REQUIRED_ROLES):
        raise HTTPException(
            status_code=403,
            detail=(
                "MFA enrollment is only available to "
                "Manager, Admin and Super Admin accounts."
            ),
        )

    if current_user.mfa_enabled:
        raise HTTPException(
            status_code=409,
            detail="Multi-factor authentication is already enabled.",
        )

    if current_user.mfa_secret_encrypted:
        secret = decrypt_mfa_secret(current_user.mfa_secret_encrypted)

    else:
        secret = generate_totp_secret()
        current_user.mfa_secret_encrypted = encrypt_mfa_secret(secret)

        record_audit_event(
            db,
            actor_user_id=current_user.id,
            action="auth.mfa_setup_started",
            entity_type="user",
            entity_id=current_user.id,
            details={},
        )

        db.commit()

    return MFASetupResponse(
        secret=secret,
        otpauth_uri=build_otpauth_uri(secret, current_user.email),
        message=(
            "Add this account to an authenticator app, "
            "then confirm with a six-digit code."
        ),
    )


@router.post(
    "/mfa/confirm",
    response_model=MFARecoveryCodesResponse,
)
def confirm_mfa(
    payload: MFAConfirmRequest,
    response: Response,
    current_user_and_session=Depends(
        get_current_user_session_for_mfa_setup
    ),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"

    current_user, active_session = current_user_and_session

    # Lock and reload the user before consuming the enrollment code.
    # This prevents concurrent requests from confirming MFA with
    # the same TOTP time step.
    current_user = db.scalar(
        select(User)
        .where(User.id == current_user.id)
        .execution_options(populate_existing=True)
        .with_for_update()
    )

    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication.",
        )

    roles = set(get_user_roles(db, current_user.id))

    if not roles.intersection(MFA_REQUIRED_ROLES):
        raise HTTPException(
            status_code=403,
            detail=(
                "MFA enrollment is only available to "
                "Manager, Admin and Super Admin accounts."
            ),
        )

    if current_user.mfa_enabled:
        raise HTTPException(
            status_code=409,
            detail="Multi-factor authentication is already enabled.",
        )

    if not current_user.mfa_secret_encrypted:
        raise HTTPException(
            status_code=400,
            detail="Start MFA setup before confirming it.",
        )

    secret = decrypt_mfa_secret(current_user.mfa_secret_encrypted)

    matched_step = matching_totp_step(secret, payload.code)

    if (
        matched_step is None
        or (
            current_user.mfa_last_used_step is not None
            and matched_step <= current_user.mfa_last_used_step
        )
    ):
        raise HTTPException(
            status_code=400,
            detail="The authenticator code is invalid, expired or already used.",
        )

    current_user.mfa_last_used_step = matched_step

    recovery_codes, recovery_hashes = generate_recovery_codes()

    current_user.mfa_enabled = True
    current_user.mfa_recovery_codes = recovery_hashes

    active_session.mfa_verified_at = datetime.now(UTC)

    other_sessions = db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == current_user.id,
            UserSession.id != active_session.id,
            UserSession.revoked_at.is_(None),
        )
        .with_for_update()
    ).all()

    for other_session in other_sessions:
        other_session.revoked_at = datetime.now(UTC)
        other_session.refresh_token_hash = None
        other_session.previous_refresh_token_hash = None

    record_audit_event(
        db,
        actor_user_id=current_user.id,
        action="auth.mfa_enabled",
        entity_type="user",
        entity_id=current_user.id,
        details={"recovery_code_count": len(recovery_codes)},
    )

    db.commit()

    return MFARecoveryCodesResponse(
        enabled=True,
        recovery_codes=recovery_codes,
        message=(
            "Save these recovery codes securely. "
            "Each code can be used once; they will not be shown again."
        ),
    )
