import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.roles import STAFF, MANAGER, ADMIN
from app.models.role import Role, UserRole
from app.models.user import User
from app.models.staff_invitation import StaffInvitation
from app.schemas.staff import StaffCreate, StaffUpdate
from app.services.email_delivery_service import send_staff_invitation_email
from app.services.security import hash_password


MANAGED_ROLES = {STAFF, MANAGER, ADMIN}
INVITATION_EXPIRY_HOURS = 24


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _hash_invitation_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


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


def list_staff(db: Session) -> list[dict]:
    users = db.scalars(
        select(User)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name.in_(MANAGED_ROLES))
        .order_by(User.created_at.desc())
    ).unique().all()

    return [_staff_response_data(db, user) for user in users]


def get_staff(db: Session, user_id: int) -> dict | None:
    user = db.get(User, user_id)

    if user is None or _staff_role_name(db, user_id) is None:
        return None

    return _staff_response_data(db, user)


def create_staff(db: Session, data: StaffCreate, invited_by_user_id: int) -> dict:
    email = str(data.email).strip().lower()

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

        send_staff_invitation_email(
            recipient_email=user.email,
            first_name=user.first_name,
            activation_url=activation_url,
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

    changes = data.model_dump(exclude_unset=True)
    new_role_name = changes.pop("role", None)
    new_active_status = changes.get("is_active")

    if user_id == acting_user_id:
        if new_role_name is not None:
            raise ValueError("You cannot change your own staff role.")

        if new_active_status is False:
            raise ValueError("You cannot deactivate your own account.")

    if new_active_status is True and not user.is_email_verified:
        raise ValueError(
            "Staff accounts must complete invitation activation first."
        )

    for field in ("first_name", "last_name", "phone", "is_active"):
        if field in changes:
            setattr(user, field, changes[field])

    try:
        if new_role_name is not None:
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

        db.commit()
        db.refresh(user)

        return _staff_response_data(db, user)

    except Exception:
        db.rollback()
        raise