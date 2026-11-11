
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import PRIVILEGED_ACCOUNT_MANAGE
from app.database.session import get_db
from app.models.role import Role, UserRole
from app.models.user import User
from app.services.super_admin_service import (
    get_super_admin_overview,
)


router = APIRouter(
    prefix="/super-admin/dashboard",
    tags=["SUPER_ADMIN Dashboard"],
)


def require_super_admin(
    current_user: User = Depends(
        require_permission(PRIVILEGED_ACCOUNT_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> User:
    super_admin_role = db.scalar(
        select(UserRole.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            UserRole.user_id == current_user.id,
            Role.name == "super_admin",
        )
        .limit(1)
    )

    if super_admin_role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SUPER_ADMIN access required.",
        )

    return current_user


@router.get("/overview")
def get_dashboard_overview(
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    return get_super_admin_overview(db)
