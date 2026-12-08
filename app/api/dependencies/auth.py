from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import InvalidTokenError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.role import Role, UserRole
from app.models.user import User
from app.models.user_session import UserSession
from app.services.session_service import get_active_user_session
from app.services.token_service import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)
MFA_REQUIRED_ROLES = {"manager", "admin", "super_admin"}


def _resolve_current_user(credentials, db: Session, enforce_mfa: bool) -> tuple[User, UserSession]:
    authentication_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise authentication_error
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
        session_id = payload["sid"]
        token_jti = payload["jti"]
    except (InvalidTokenError, ValueError, KeyError, TypeError):
        raise authentication_error

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise authentication_error
    if not user.is_email_verified:
        raise HTTPException(status_code=403, detail="Please verify your email address.")
    active_session = get_active_user_session(db, session_id, token_jti, user_id)
    if active_session is None:
        raise authentication_error

    if enforce_mfa:
        roles = set(db.scalars(select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)).all())
        if roles.intersection(MFA_REQUIRED_ROLES) and (not user.mfa_enabled or active_session.mfa_verified_at is None):
            raise HTTPException(status_code=403, detail="Multi-factor authentication setup or verification is required for this account.")
    return user, active_session


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    user, _ = _resolve_current_user(credentials, db, enforce_mfa=True)
    return user


def get_current_user_for_mfa_setup(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    user, _ = _resolve_current_user(credentials, db, enforce_mfa=False)
    return user


def get_current_user_session_for_mfa_setup(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> tuple[User, UserSession]:
    return _resolve_current_user(credentials, db, enforce_mfa=False)
