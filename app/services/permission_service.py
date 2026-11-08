
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import ALL_PERMISSIONS
from app.core.role_permissions import ROLE_PERMISSIONS
from app.core.roles import ALL_ROLES
from app.models.permission import Permission, RolePermission
from app.models.role import Role, UserRole


def seed_roles_and_permissions(db: Session) -> None:
    """Create roles and permissions, then synchronize role assignments."""

    # Create missing roles.
    roles_by_name = {
        role.name: role
        for role in db.scalars(select(Role)).all()
    }

    for role_name in ALL_ROLES:
        if role_name not in roles_by_name:
            role = Role(name=role_name)
            db.add(role)
            roles_by_name[role_name] = role

    # Create missing permissions.
    permissions_by_code = {
        permission.code: permission
        for permission in db.scalars(select(Permission)).all()
    }

    for permission_code in ALL_PERMISSIONS:
        if permission_code not in permissions_by_code:
            permission = Permission(code=permission_code)
            db.add(permission)
            permissions_by_code[permission_code] = permission

    db.flush()

    # Synchronize assignments for roles defined in ROLE_PERMISSIONS.
    for role_name, permission_codes in ROLE_PERMISSIONS.items():
        role = roles_by_name[role_name]

        desired_permission_ids = {
            permissions_by_code[code].id
            for code in permission_codes
        }

        existing_assignments = db.scalars(
            select(RolePermission).where(
                RolePermission.role_id == role.id
            )
        ).all()

        existing_permission_ids = {
            assignment.permission_id
            for assignment in existing_assignments
        }

        # Remove assignments no longer present in the mapping.
        for assignment in existing_assignments:
            if assignment.permission_id not in desired_permission_ids:
                db.delete(assignment)

        # Add assignments missing from the database.
        for permission_id in (
            desired_permission_ids - existing_permission_ids
        ):
            db.add(
                RolePermission(
                    role_id=role.id,
                    permission_id=permission_id,
                )
            )

    # Transaction control remains with the caller.
    db.flush()


def get_user_permissions(db: Session, user_id: int) -> set[str]:
    """Return permissions granted to a user through their roles."""

    permission_codes = db.scalars(
        select(Permission.code)
        .distinct()
        .join(
            RolePermission,
            RolePermission.permission_id == Permission.id,
        )
        .join(
            UserRole,
            UserRole.role_id == RolePermission.role_id,
        )
        .where(UserRole.user_id == user_id)
    ).all()

    return set(permission_codes)


def user_has_permission(
    db: Session,
    user_id: int,
    permission_code: str,
) -> bool:
    """Check whether a user has a specific permission."""

    permission_id = db.scalar(
        select(Permission.id)
        .join(
            RolePermission,
            RolePermission.permission_id == Permission.id,
        )
        .join(
            UserRole,
            UserRole.role_id == RolePermission.role_id,
        )
        .where(
            UserRole.user_id == user_id,
            Permission.code == permission_code,
        )
        .limit(1)
    )

    return permission_id is not None
