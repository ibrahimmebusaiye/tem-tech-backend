import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.user_session import UserSession


def create_user_session(
    db: Session,
    user_id: int,
) -> UserSession:
    now = datetime.now(timezone.utc)

    user_session = UserSession(
        session_id=str(uuid.uuid4()),
        token_jti=str(uuid.uuid4()),
        user_id=user_id,
        expires_at=now + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        ),
    )

    db.add(user_session)
    db.flush()

    return user_session


def get_active_user_session(
    db: Session,
    session_id: str,
    token_jti: str,
    user_id: int,
) -> UserSession | None:
    now = datetime.now(timezone.utc)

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
        select(UserSession).where(
            UserSession.session_id == session_id,
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
    )

    if user_session is None:
        return False

    user_session.revoked_at = datetime.now(timezone.utc)
    db.commit()

    return True