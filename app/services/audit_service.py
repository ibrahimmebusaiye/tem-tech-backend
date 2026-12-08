from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.roles import ALL_ROLES
from app.models.audit_event import AuditEvent
from app.models.role import Role, UserRole


def get_actor_primary_role(db: Session, user_id: int) -> str:
    roles = set(
        db.scalars(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user_id)
        ).all()
    )
    for role in ("super_admin", "admin", "manager", "staff", "engineer", "customer"):
        if role in roles and role in ALL_ROLES:
            return role
    return "unknown"


def record_audit_event(
    db: Session,
    *,
    actor_user_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int | str,
    details: dict | None = None,
    actor_role: str | None = None,
) -> AuditEvent:
    if actor_role is None and actor_user_id is not None:
        actor_role = get_actor_primary_role(db, actor_user_id)

    event = AuditEvent(
        actor_user_id=actor_user_id,
        actor_role=actor_role or "system",
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details=details or {},
    )
    db.add(event)
    db.flush()
    return event
