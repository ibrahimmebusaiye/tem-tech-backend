
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.user import User
from app.schemas.auth import (
    CustomerLoginRequest,
    CustomerRegisterRequest,
    CustomerResponse,
    EmailVerificationConfirmRequest,
    EmailVerificationRequest,
    EmailVerificationResponse,
    LoginResponse,
)
from app.services.auth_service import (
    authenticate_user,
    register_customer,
)
from app.services.email_delivery_service import (
    EmailDeliveryError,
    send_verification_email,
)
from app.services.email_verification_service import (
    create_verification_code,
    verify_email_code,
)
from app.services.token_service import (
    create_access_token,
    decode_access_token,
)
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.dependencies.auth import get_current_user
from app.services.session_service import (
    create_user_session,
    revoke_user_session,
)
from app.services.auth_service import (
    authenticate_user,
    get_user_roles,
    register_customer,
)

from app.schemas.auth import (
    CustomerLoginRequest,
    CustomerRegisterRequest,
    CustomerResponse,
    EmailVerificationConfirmRequest,
    EmailVerificationRequest,
    EmailVerificationResponse,
    LoginResponse,
    AuthenticatedUserResponse,
)


router = APIRouter(prefix="/auth", tags=["Authentication"])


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
    db: Session = Depends(get_db),
):
    try:
        user = authenticate_user(db, credentials)

        user_session = create_user_session(
            db=db,
            user_id=user.id,
        )

        access_token = create_access_token(
            user_id=user.id,
            session_id=user_session.session_id,
            token_jti=user_session.token_jti,
        )

        db.commit()

        return LoginResponse(
    		access_token=access_token,
    		token_type="bearer",
    		roles=get_user_roles(db, user.id),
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

    user = db.scalar(
        select(User).where(User.email == email)
    )

    if user is None:
        return EmailVerificationResponse(
            message=(
                "If the account exists and needs verification, "
                "verification instructions will be sent."
            )
        )

    if user.is_email_verified:
        return EmailVerificationResponse(
            message="This email address is already verified."
        )

    try:
        # Generate and temporarily store the hashed code.
        code = create_verification_code(db, user)

        # Send the actual verification email.
        send_verification_email(user.email, code)

        # Save the verification record after successful delivery.
        db.commit()

    except EmailDeliveryError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to send the verification email.",
        ) from exc

    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process the verification request.",
        ) from exc

    return EmailVerificationResponse(
        message="Verification email sent successfully."
    )


@router.post(
    "/verify-email/confirm",
    response_model=EmailVerificationResponse,
)
def confirm_email_verification(
    request: EmailVerificationConfirmRequest,
    db: Session = Depends(get_db),
):
    email = str(request.email).strip().lower()

    user = db.scalar(
        select(User).where(User.email == email)
    )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The verification request could not be completed.",
        )

    if user.is_email_verified:
        return EmailVerificationResponse(
            message="This email address is already verified."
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
            detail="The code is invalid or expired. Request a new code.",
        )

    return EmailVerificationResponse(
        message="Email verified successfully."
    )

logout_bearer_scheme = HTTPBearer(auto_error=False)


@router.post("/logout")
def logout(
    credentials: HTTPAuthorizationCredentials = Depends(
        logout_bearer_scheme
    ),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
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

        return {"message": "Logged out successfully."}

    except HTTPException:
        raise

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to complete logout.",
        ) from exc