from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.roles import ADMIN, MANAGER, STAFF, SUPER_ADMIN
from app.models.role import Role, UserRole
from app.models.user import User

OPERATIONAL_ROLES = {STAFF, MANAGER, ADMIN, SUPER_ADMIN}

def require_active_operational_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None or not user.is_active or not user.is_email_verified:
        raise ValueError("Assigned user must be an active staff member.")
    role = db.scalar(
        select(Role.id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id, Role.name.in_(OPERATIONAL_ROLES))
        .limit(1)
    )
    if role is None:
        raise ValueError("Assigned user must have an operational staff role.")
    return user
