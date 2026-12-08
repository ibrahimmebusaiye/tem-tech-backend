from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.roles import ADMIN, ALL_ROLES, ENGINEER, MANAGER, STAFF, SUPER_ADMIN
from app.models.engineer_application import EngineerApplication
from app.models.role import Role, UserRole
from app.models.user import User
from app.models.user_session import UserSession
from app.services.audit_service import record_audit_event

PRIVILEGED_ROLES = {STAFF, MANAGER, ADMIN, SUPER_ADMIN}

def get_user_roles_for_admin(db: Session, user_id: int) -> list[str] | None:
    if db.get(User, user_id) is None:
        return None
    return sorted(set(db.scalars(select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)).all()))

def assign_user_roles(db: Session, user_id: int, roles: list[str], actor_user_id: int) -> list[str]:
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if target is None:
        raise LookupError("User not found.")
    requested = set(roles)
    if not requested or not requested.issubset(set(ALL_ROLES)):
        raise ValueError("At least one valid role is required.")
    if requested & PRIVILEGED_ROLES and len(requested) != 1:
        raise ValueError("Privileged staff roles must be assigned individually.")
    if ENGINEER in requested:
        approved = db.scalar(select(EngineerApplication.id).where(EngineerApplication.user_id == user_id, EngineerApplication.status == "approved").limit(1))
        if approved is None:
            raise ValueError("Engineer role can only be assigned after final engineer application approval.")
    if requested & PRIVILEGED_ROLES and (not target.is_active or not target.is_email_verified):
        raise ValueError("Privileged roles require an active, email-verified account.")

    current_roles = set(get_user_roles_for_admin(db, user_id) or [])
    if SUPER_ADMIN in current_roles and SUPER_ADMIN not in requested:
        other_super_admins = db.scalar(
            select(func.count(func.distinct(UserRole.user_id)))
            .join(Role, Role.id == UserRole.role_id)
            .join(User, User.id == UserRole.user_id)
            .where(Role.name == SUPER_ADMIN, User.is_active.is_(True), UserRole.user_id != user_id)
        ) or 0
        if other_super_admins < 1:
            raise ValueError("The last active Super Admin cannot be demoted.")

    role_rows = {role.name: role for role in db.scalars(select(Role).where(Role.name.in_(requested))).all()}
    if set(role_rows) != requested:
        raise RuntimeError("One or more canonical roles have not been seeded.")

    assignments = db.scalars(select(UserRole).where(UserRole.user_id == user_id).with_for_update()).all()
    previous = sorted(current_roles)
    for assignment in assignments:
        db.delete(assignment)
    db.flush()
    for role_name in sorted(requested):
        db.add(UserRole(user_id=user_id, role_id=role_rows[role_name].id))

    # Role changes revoke existing sessions so permissions are re-evaluated
    # only after a fresh authenticated session is established.
    sessions = db.scalars(select(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None)).with_for_update()).all()
    from datetime import datetime
    now = datetime.now(UTC)
    for session in sessions:
        session.revoked_at = now
        session.refresh_token_hash = None
        session.previous_refresh_token_hash = None

    record_audit_event(db, actor_user_id=actor_user_id, action="user.roles_updated", entity_type="user", entity_id=user_id, details={"previous_roles": previous, "new_roles": sorted(requested)})
    db.commit()
    return sorted(requested)


def reset_user_mfa(db: Session, target_user_id: int, actor_user_id: int) -> User:
    target = db.scalar(select(User).where(User.id == target_user_id).with_for_update())
    if target is None:
        raise LookupError("User not found.")
    if target.id == actor_user_id:
        raise ValueError("A Super Admin cannot reset their own MFA through this operation.")
    target_roles = set(get_user_roles_for_admin(db, target.id) or [])
    if not target_roles.intersection({"manager", "admin", "super_admin"}):
        raise ValueError("MFA reset is only applicable to Manager, Admin and Super Admin accounts.")
    target.mfa_enabled = False
    target.mfa_secret_encrypted = None
    target.mfa_last_used_step = None
    target.mfa_recovery_codes = []
    sessions = db.scalars(select(UserSession).where(UserSession.user_id == target.id, UserSession.revoked_at.is_(None)).with_for_update()).all()
    for session in sessions:
        session.revoked_at = datetime.now(UTC)
        session.refresh_token_hash = None
        session.previous_refresh_token_hash = None
    record_audit_event(db, actor_user_id=actor_user_id, action="auth.mfa_reset_by_super_admin", entity_type="user", entity_id=target.id, details={"revoked_sessions": len(sessions)})
    db.commit()
    db.refresh(target)
    return target
