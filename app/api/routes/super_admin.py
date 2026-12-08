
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


from app.core.permissions import ROLE_MANAGE
from app.schemas.role_management import (
    UserRoleAssignmentResponse,
    UserRoleAssignmentUpdate,
)
from app.services.role_management_service import (
    assign_user_roles,
    get_user_roles_for_admin,
    reset_user_mfa,
)

user_admin_router = APIRouter(prefix="/super-admin/users", tags=["Super Admin — User Governance"])


@user_admin_router.get("/{user_id}/roles", response_model=UserRoleAssignmentResponse)
def get_user_role_assignments(
    user_id: int,
    current_user: User = Depends(require_permission(ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    # The permission is assigned only to Super Admin, and this additional
    # check prevents accidental privilege inheritance from custom DB rows.
    require_super_admin(current_user, db)
    roles = get_user_roles_for_admin(db, user_id)
    if roles is None:
        raise HTTPException(status_code=404, detail="User not found.")
    return UserRoleAssignmentResponse(user_id=user_id, roles=roles, updated=False)


@user_admin_router.put("/{user_id}/roles", response_model=UserRoleAssignmentResponse)
def update_user_role_assignments(
    user_id: int,
    payload: UserRoleAssignmentUpdate,
    current_user: User = Depends(require_permission(ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    require_super_admin(current_user, db)
    try:
        roles = assign_user_roles(db, user_id, payload.roles, current_user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return UserRoleAssignmentResponse(user_id=user_id, roles=roles, updated=True)


@user_admin_router.get("/role-permission-matrix")
def get_role_permission_matrix(
    current_user: User = Depends(require_permission(ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    require_super_admin(current_user, db)
    from app.core.permissions import ALL_PERMISSIONS
    from app.core.role_permissions import ROLE_PERMISSIONS
    return {
        "roles": {
            role_name: sorted(permission_codes)
            for role_name, permission_codes in ROLE_PERMISSIONS.items()
        },
        "permission_catalogue": sorted(ALL_PERMISSIONS),
        "management_note": "Permission policy is version-controlled and updated through reviewed backend releases; it is not editable from the ordinary dashboard.",
    }


@user_admin_router.post("/{user_id}/mfa-reset")
def reset_user_mfa_endpoint(user_id: int, current_user: User = Depends(require_permission(ROLE_MANAGE)), db: Session = Depends(get_db)):
    require_super_admin(current_user, db)
    try:
        target = reset_user_mfa(db, user_id, current_user.id)
        return {"message": "MFA was reset. The user must enroll again before accessing privileged dashboards.", "user_id": target.id, "mfa_enabled": target.mfa_enabled}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
