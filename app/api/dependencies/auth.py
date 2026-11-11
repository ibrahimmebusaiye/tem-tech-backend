from fastapi import Depends, HTTPException, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from jwt.exceptions import InvalidTokenError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.user import User
from app.services.session_service import get_active_user_session
from app.services.token_service import decode_access_token


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:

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

    except (
        InvalidTokenError,
        ValueError,
        KeyError,
        TypeError,
    ):
        raise authentication_error

    user = db.get(User, user_id)

    if user is None or not user.is_active:
        raise authentication_error

    if not user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address.",
        )

    active_session = get_active_user_session(
        db=db,
        session_id=session_id,
        token_jti=token_jti,
        user_id=user_id,
    )

    if active_session is None:
        raise authentication_error

    return user