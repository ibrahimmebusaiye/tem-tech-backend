
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.roles import CUSTOMER
from app.models.order import Order
from app.models.role import Role, UserRole
from app.models.user import User
from app.models.user_session import UserSession
from app.schemas.customer import CustomerManagementUpdate
from app.services.audit_service import record_audit_event
from app.services.order_service import list_customer_orders


def _is_customer(db: Session, user_id: int) -> bool:
    customer_id = db.scalar(
        select(Role.id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(
            UserRole.user_id == user_id,
            Role.name == CUSTOMER,
        )
        .limit(1)
    )

    return customer_id is not None


def _customer_response_data(user: User) -> dict:
    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "phone": user.phone,
        "is_active": user.is_active,
        "is_email_verified": user.is_email_verified,
        "created_at": user.created_at,
        "updated_at": user.updated_at,
    }


def list_customers(
    db: Session,
    search: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> list[dict]:

    query = (
        select(User)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name == CUSTOMER)
    )

    if search and search.strip():
        search_term = f"%{search.strip()}%"

        query = query.where(
            User.first_name.ilike(search_term)
            | User.last_name.ilike(search_term)
            | User.email.ilike(search_term)
            | User.phone.ilike(search_term)
        )

    users = db.scalars(
        query
        .order_by(User.created_at.desc(), User.id.desc())
        .offset(skip)
        .limit(limit)
    ).unique().all()

    return [
        _customer_response_data(user)
        for user in users
    ]


def get_customer(
    db: Session,
    customer_id: int,
) -> dict | None:

    user = db.get(User, customer_id)

    if user is None or not _is_customer(db, customer_id):
        return None

    return _customer_response_data(user)


def get_customer_orders(
    db: Session,
    customer_id: int,
    skip: int = 0,
    limit: int = 50,
) -> list[Order] | None:

    if not _is_customer(db, customer_id):
        return None

    return list_customer_orders(db, customer_id, skip=skip, limit=limit)


def update_customer(
    db: Session,
    customer_id: int,
    data: CustomerManagementUpdate,
    actor_user_id: int | None = None,
) -> dict | None:

    user = db.scalar(
        select(User)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            User.id == customer_id,
            Role.name == CUSTOMER,
        )
        .with_for_update()
    )

    if user is None:
        return None

    changes = data.model_dump(exclude_unset=True)

    if not changes:
        raise ValueError(
            "Provide at least one customer field to update."
        )

    for field in ("first_name", "last_name"):
        if field in changes:
            value = changes[field]

            if value is None or not value.strip():
                raise ValueError(
                    f"{field.replace('_', ' ').capitalize()} "
                    "cannot be empty."
                )

            changes[field] = value.strip()

    if "phone" in changes and changes["phone"] is not None:
        changes["phone"] = changes["phone"].strip() or None

    for field, value in changes.items():
        setattr(user, field, value)

    try:
        if actor_user_id is not None:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                action="customer.updated",
                entity_type="user",
                entity_id=user.id,
                details={"changed_fields": sorted(changes.keys())},
            )

        if changes.get("is_active") is False:
            now = datetime.now(UTC)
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

        return _customer_response_data(user)

    except Exception:
        db.rollback()
        raise


def get_customer_statistics(db: Session) -> dict:

    total_customers = db.scalar(
        select(func.count(User.id))
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name == CUSTOMER)
    ) or 0

    active_customers = db.scalar(
        select(func.count(User.id))
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            Role.name == CUSTOMER,
            User.is_active.is_(True),
        )
    ) or 0

    verified_customers = db.scalar(
        select(func.count(User.id))
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            Role.name == CUSTOMER,
            User.is_email_verified.is_(True),
        )
    ) or 0

    return {
        "total_customers": total_customers,
        "active_customers": active_customers,
        "inactive_customers": (
            total_customers - active_customers
        ),
        "verified_customers": verified_customers,
        "unverified_customers": (
            total_customers - verified_customers
        ),
    }
