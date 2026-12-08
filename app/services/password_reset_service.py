import hashlib
import hmac
import html
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User
from app.models.user_session import UserSession
from app.services.audit_service import record_audit_event
from app.services.notification_service import enqueue_email
from app.services.security import hash_password


def _hash_reset_token(token: str) -> str:
    secret = settings.JWT_SECRET_KEY.get_secret_value().encode("utf-8")
    return hmac.new(secret, token.encode("utf-8"), hashlib.sha256).hexdigest()


def request_password_reset(db: Session, email: str) -> None:
    email = email.strip().lower()
    user = db.scalar(
        select(User).where(User.email == email).with_for_update()
    )
    if user is None or not user.is_active or not user.is_email_verified:
        return

    now = datetime.now(UTC)
    old_tokens = db.scalars(
        select(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .with_for_update()
    ).all()
    for old_token in old_tokens:
        old_token.used_at = now

    raw_token = secrets.token_urlsafe(48)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=_hash_reset_token(raw_token),
            expires_at=now + timedelta(
                minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
            ),
        )
    )
    reset_url = (
        f"{settings.FRONTEND_BASE_URL.rstrip('/')}"
        f"/password-reset?token={quote(raw_token)}"
    )

    try:
        safe_reset_url = html.escape(reset_url, quote=True)
        enqueue_email(
            db,
            user.email,
            "Reset your TEM-TECH account password",
            f"Reset your TEM-TECH password using this link: {reset_url}. The link expires in {settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES} minutes.",
            f'<p>We received a request to reset your TEM-TECH password.</p><p><a href="{safe_reset_url}">Reset password</a></p><p>This link expires in {settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES} minutes.</p>',
        )
        record_audit_event(
            db,
            actor_user_id=user.id,
            action="auth.password_reset_requested",
            entity_type="user",
            entity_id=user.id,
            details={},
        )
        db.commit()
    except Exception:
        db.rollback()
        # The API response remains generic and does not reveal account existence.
        raise


def confirm_password_reset(
    db: Session,
    raw_token: str,
    new_password: str,
) -> bool:
    now = datetime.now(UTC)
    token = db.scalar(
        select(PasswordResetToken)
        .where(
            PasswordResetToken.token_hash == _hash_reset_token(raw_token),
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
        .with_for_update()
    )
    if token is None:
        return False

    user = db.scalar(
        select(User).where(User.id == token.user_id).with_for_update()
    )
    if user is None or not user.is_active:
        return False

    try:
        user.password_hash = hash_password(new_password)
        token.used_at = now

        active_sessions = db.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
            )
            .with_for_update()
        ).all()
        for active_session in active_sessions:
            active_session.revoked_at = now
            active_session.refresh_token_hash = None
            active_session.previous_refresh_token_hash = None

        record_audit_event(
            db,
            actor_user_id=user.id,
            action="auth.password_reset_completed",
            entity_type="user",
            entity_id=user.id,
            details={"revoked_sessions": len(active_sessions)},
        )
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
