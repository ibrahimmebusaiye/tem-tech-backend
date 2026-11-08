
from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.services.permission_service import user_has_permission


def require_permission(permission_code: str):
    """Require an authenticated user to have a specific permission."""

    if not permission_code or not permission_code.strip():
        raise ValueError("Permission code cannot be empty.")

    def permission_checker(
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        has_permission = user_has_permission(
            db=db,
            user_id=current_user.id,
            permission_code=permission_code,
        )

        if not has_permission:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )

        return current_user

    return permission_checker
