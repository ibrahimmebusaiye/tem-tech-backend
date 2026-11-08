from sqlalchemy import select

from app.database.session import SessionLocal
from app.models.permission import Permission, RolePermission
from app.models.role import Role


db = SessionLocal()

try:
    admin_role = db.scalar(
        select(Role).where(Role.name == "admin")
    )

    if admin_role is None:
        raise RuntimeError("Admin role was not found.")

    permission = db.scalar(
        select(Permission).where(
            Permission.code == "order:create"
        )
    )

    if permission is None:
        permission = Permission(code="order:create")
        db.add(permission)
        db.flush()

    assignment = db.scalar(
        select(RolePermission).where(
            RolePermission.role_id == admin_role.id,
            RolePermission.permission_id == permission.id,
        )
    )

    if assignment is None:
        db.add(
            RolePermission(
                role_id=admin_role.id,
                permission_id=permission.id,
            )
        )

    db.commit()
    print("Admin role now has order:create.")

except Exception:
    db.rollback()
    raise

finally:
    db.close()