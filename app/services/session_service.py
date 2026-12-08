import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.user_session import UserSession


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_user_session(
    db: Session,
    user_id: int,
) -> tuple[UserSession, str]:
    now = datetime.now(UTC)
    refresh_token = secrets.token_urlsafe(48)

    user_session = UserSession(
        session_id=str(uuid.uuid4()),
        token_jti=str(uuid.uuid4()),
        user_id=user_id,
        expires_at=now + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        ),
        refresh_token_hash=hash_refresh_token(refresh_token),
        refresh_expires_at=now + timedelta(
            days=settings.REFRESH_TOKEN_EXPIRE_DAYS
        ),
        last_seen_at=now,
    )

    db.add(user_session)
    db.flush()

    return user_session, refresh_token


def rotate_refresh_token(
    db: Session,
    raw_refresh_token: str,
) -> tuple[UserSession | None, str | None, bool]:
    # Returns (session, new raw token, reuse detected). A previously
    # rotated token revokes the session as a replay/reuse signal.
    now = datetime.now(UTC)
    token_hash = hash_refresh_token(raw_refresh_token)

    user_session = db.scalar(
        select(UserSession)
        .where(
            UserSession.refresh_token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.refresh_expires_at > now,
        )
        .with_for_update()
    )

    if user_session is None:
        reused_session = db.scalar(
            select(UserSession)
            .where(
                UserSession.previous_refresh_token_hash == token_hash,
                UserSession.revoked_at.is_(None),
                UserSession.refresh_expires_at > now,
            )
            .with_for_update()
        )
        if reused_session is None:
            return None, None, False

        reused_session.revoked_at = now
        reused_session.refresh_token_hash = None
        reused_session.previous_refresh_token_hash = None
        db.flush()
        return reused_session, None, True

    new_refresh_token = secrets.token_urlsafe(48)
    old_hash = user_session.refresh_token_hash

    user_session.previous_refresh_token_hash = old_hash
    user_session.refresh_token_hash = hash_refresh_token(new_refresh_token)
    user_session.token_jti = str(uuid.uuid4())
    user_session.expires_at = now + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    user_session.last_seen_at = now
    db.flush()

    return user_session, new_refresh_token, False


def get_active_user_session(
    db: Session,
    session_id: str,
    token_jti: str,
    user_id: int,
) -> UserSession | None:
    now = datetime.now(UTC)

    return db.scalar(
        select(UserSession).where(
            UserSession.session_id == session_id,
            UserSession.token_jti == token_jti,
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
    )


def revoke_user_session(
    db: Session,
    session_id: str,
    user_id: int,
) -> bool:
    user_session = db.scalar(
        select(UserSession)
        .where(
            UserSession.session_id == session_id,
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
        .with_for_update()
    )

    if user_session is None:
        return False

    user_session.revoked_at = datetime.now(UTC)
    user_session.refresh_token_hash = None
    user_session.previous_refresh_token_hash = None
    db.flush()
    return True


def revoke_all_user_sessions(db: Session, user_id: int) -> int:
    now = datetime.now(UTC)
    sessions = db.scalars(
        select(UserSession).where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        ).with_for_update()
    ).all()
    for user_session in sessions:
        user_session.revoked_at = now
        user_session.refresh_token_hash = None
        user_session.previous_refresh_token_hash = None
    db.flush()
    return len(sessions)


def list_active_user_sessions(db: Session, user_id: int) -> list[UserSession]:
    now = datetime.now(UTC)
    return db.scalars(
        select(UserSession).where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.refresh_expires_at > now,
        ).order_by(UserSession.last_seen_at.desc(), UserSession.created_at.desc())
    ).all()
