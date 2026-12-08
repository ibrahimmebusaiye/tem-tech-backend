import hashlib
import html
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.roles import ADMIN, MANAGER, STAFF, SUPER_ADMIN
from app.models.role import Role, UserRole
from app.models.staff_invitation import StaffInvitation
from app.models.user import User
from app.models.user_session import UserSession
from app.schemas.staff import StaffCreate, StaffUpdate
from app.services.audit_service import record_audit_event
from app.services.notification_service import enqueue_email
from app.services.security import hash_password

MANAGED_ROLES = {STAFF, MANAGER, ADMIN}
INVITATION_EXPIRY_HOURS = 24


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _hash_invitation_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _actor_roles(db: Session, user_id: int) -> set[str]:
    return set(
        db.scalars(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user_id)
        ).all()
    )


def _staff_role_name(db: Session, user_id: int) -> str | None:
    return db.scalar(
        select(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(
            UserRole.user_id == user_id,
            Role.name.in_(MANAGED_ROLES),
        )
    )


def _staff_response_data(db: Session, user: User) -> dict:
    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "phone": user.phone,
        "is_active": user.is_active,
        "is_email_verified": user.is_email_verified,
        "role": _staff_role_name(db, user.id),
        "created_at": user.created_at,
        "updated_at": user.updated_at,
    }


def list_staff(db: Session, skip: int = 0, limit: int = 50) -> list[dict]:
    users = db.scalars(
        select(User)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name.in_(MANAGED_ROLES))
        .order_by(User.created_at.desc(), User.id.desc())
        .offset(skip)
        .limit(limit)
    ).unique().all()

    return [_staff_response_data(db, user) for user in users]


def get_staff(db: Session, user_id: int) -> dict | None:
    user = db.get(User, user_id)

    if user is None or _staff_role_name(db, user_id) is None:
        return None

    return _staff_response_data(db, user)


def create_staff(db: Session, data: StaffCreate, invited_by_user_id: int) -> dict:
    email = str(data.email).strip().lower()
    actor_roles = _actor_roles(db, invited_by_user_id)

    if SUPER_ADMIN not in actor_roles:
        raise PermissionError("Only Super Admin can create staff accounts.")

    if data.role not in MANAGED_ROLES:
        raise ValueError("The requested account role is not allowed.")

    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise ValueError("An account with this email already exists.")

    role = db.scalar(select(Role).where(Role.name == data.role))

    if role is None:
        raise RuntimeError("The requested role has not been initialized.")

    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_invitation_token(raw_token)

    activation_url = (
        f"{settings.FRONTEND_BASE_URL.rstrip('/')}"
        f"/staff/activate?token={quote(raw_token)}"
    )

    # A random unknown password prevents the pending account from
    # having a usable password before invitation activation.
    user = User(
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        email=email,
        password_hash=hash_password(secrets.token_urlsafe(48)),
        phone=data.phone,
        is_active=False,
        is_email_verified=False,
    )

    try:
        db.add(user)
        db.flush()

        db.add(UserRole(user_id=user.id, role_id=role.id))

        invitation = StaffInvitation(
            user_id=user.id,
            invited_by_user_id=invited_by_user_id,
            token_hash=token_hash,
            expires_at=_utcnow() + timedelta(
                hours=INVITATION_EXPIRY_HOURS
            ),
        )

        db.add(invitation)
        db.flush()

        record_audit_event(
            db,
            actor_user_id=invited_by_user_id,
            action="staff.invited",
            entity_type="user",
            entity_id=user.id,
            details={"assigned_role": data.role},
        )

        safe_first_name = html.escape(user.first_name)
        safe_activation_url = html.escape(activation_url, quote=True)
        enqueue_email(
            db,
            user.email,
            "TEM-TECH staff account invitation",
            f"Hello {user.first_name}, activate your TEM-TECH staff account using this link: {activation_url}. The link expires in 24 hours.",
            f'<p>Hello {safe_first_name},</p><p>You have been invited to join TEM-TECH Communication.</p><p><a href="{safe_activation_url}">Activate your staff account</a></p><p>This invitation expires in 24 hours.</p>',
        )

        db.commit()
        db.refresh(user)

        return _staff_response_data(db, user)

    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "An account with this email already exists."
        ) from exc

    except Exception:
        db.rollback()
        raise


def activate_staff_invitation(
    db: Session,
    token: str,
    password: str,
) -> bool:
    token_hash = _hash_invitation_token(token)
    now = _utcnow()

    try:
        invitation = db.scalar(
            select(StaffInvitation)
            .where(StaffInvitation.token_hash == token_hash)
            .with_for_update()
        )

        if invitation is None:
            return False

        if (
            invitation.used_at is not None
            or invitation.revoked_at is not None
            or invitation.expires_at <= now
        ):
            return False

        user = db.scalar(
            select(User)
            .where(User.id == invitation.user_id)
            .with_for_update()
        )

        if user is None:
            return False

        if user.is_active or user.is_email_verified:
            return False

        if _staff_role_name(db, user.id) not in MANAGED_ROLES:
            return False

        user.password_hash = hash_password(password)
        user.is_active = True
        user.is_email_verified = True
        invitation.used_at = now

        db.commit()
        return True

    except Exception:
        db.rollback()
        raise


def update_staff(
    db: Session,
    user_id: int,
    data: StaffUpdate,
    acting_user_id: int,
) -> dict | None:
    user = db.get(User, user_id)

    if user is None or _staff_role_name(db, user_id) is None:
        return None

    actor_roles = _actor_roles(db, acting_user_id)
    is_super_admin = SUPER_ADMIN in actor_roles

    changes = data.model_dump(exclude_unset=True)
    new_role_name = changes.pop("role", None)
    new_active_status = changes.get("is_active")

    if user_id == acting_user_id:
        if new_role_name is not None:
            raise ValueError("You cannot change your own staff role.")
        if new_active_status is False:
            raise ValueError("You cannot deactivate your own account.")

    if not is_super_admin:
        raise PermissionError("Only Super Admin can manage staff accounts.")

    if new_active_status is True and not user.is_email_verified:
        raise ValueError(
            "Staff accounts must complete invitation activation first."
        )

    for field in ("first_name", "last_name", "phone", "is_active"):
        if field in changes:
            setattr(user, field, changes[field])

    try:
        if new_role_name is not None:
            if not is_super_admin:
                raise PermissionError("Only Super Admin can change account roles.")

            if new_role_name not in MANAGED_ROLES:
                raise ValueError(
                    "The requested account role is not allowed."
                )

            new_role = db.scalar(
                select(Role).where(Role.name == new_role_name)
            )

            if new_role is None:
                raise RuntimeError(
                    "The requested role has not been initialized."
                )

            assignments = db.scalars(
                select(UserRole)
                .join(Role, Role.id == UserRole.role_id)
                .where(
                    UserRole.user_id == user.id,
                    Role.name.in_(MANAGED_ROLES),
                )
            ).all()

            if assignments:
                assignments[0].role_id = new_role.id

                for extra_assignment in assignments[1:]:
                    db.delete(extra_assignment)
            else:
                db.add(UserRole(user_id=user.id, role_id=new_role.id))

        record_audit_event(
            db,
            actor_user_id=acting_user_id,
            action="staff.updated",
            entity_type="user",
            entity_id=user.id,
            details={
                "changed_fields": sorted(changes.keys()) + (
                    ["role"] if new_role_name is not None else []
                ),
                "assigned_role": new_role_name,
                "is_active": user.is_active,
            },
        )

        if new_active_status is False:
            now = _utcnow()
            active_sessions = db.scalars(
                select(UserSession).where(
                    UserSession.user_id == user.id,
                    UserSession.revoked_at.is_(None),
                )
            ).all()
            for active_session in active_sessions:
                active_session.revoked_at = now
                active_session.refresh_token_hash = None
                active_session.previous_refresh_token_hash = None

        db.commit()
        db.refresh(user)

        return _staff_response_data(db, user)

    except Exception:
        db.rollback()
        raise