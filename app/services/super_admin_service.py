
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.role import Role, UserRole
from app.models.order import Order
from app.models.product import Product
from app.models.engineer_application import EngineerApplication
from app.models.enquiry import Enquiry


def _count(db: Session, model, condition=None) -> int:
    statement = select(func.count()).select_from(model)

    if condition is not None:
        statement = statement.where(condition)

    return int(db.scalar(statement) or 0)


def _grouped_counts(db: Session, model, column) -> dict:
    rows = db.execute(
        select(column, func.count())
        .select_from(model)
        .group_by(column)
        .order_by(column)
    ).all()

    return {
        str(value): int(count)
        for value, count in rows
    }


def get_super_admin_overview(db: Session) -> dict:
    role_rows = db.execute(
        select(
            Role.name,
            func.count(UserRole.user_id),
        )
        .outerjoin(
            UserRole,
            UserRole.role_id == Role.id,
        )
        .group_by(Role.name)
        .order_by(Role.name)
    ).all()

    users_by_role = {
        role_name: int(count)
        for role_name, count in role_rows
    }

    return {
        "users": {
            "total": _count(db, User),
            "active": _count(
                db, User, User.is_active.is_(True)
            ),
            "inactive": _count(
                db, User, User.is_active.is_(False)
            ),
            "verified": _count(
                db, User, User.is_email_verified.is_(True)
            ),
            "unverified": _count(
                db, User, User.is_email_verified.is_(False)
            ),
            "by_role": users_by_role,
        },
        "orders": {
            "total": _count(db, Order),
            "by_status": _grouped_counts(
                db, Order, Order.status
            ),
            "by_payment_status": _grouped_counts(
                db, Order, Order.payment_status
            ),
        },
        "products": {
            "total": _count(db, Product),
            "active": _count(
                db, Product, Product.is_active.is_(True)
            ),
            "inactive": _count(
                db, Product, Product.is_active.is_(False)
            ),
        },
        "engineer_applications": {
            "total": _count(db, EngineerApplication),
            "by_status": _grouped_counts(
                db,
                EngineerApplication,
                EngineerApplication.status,
            ),
        },
        "enquiries": {
            "total": _count(db, Enquiry),
            "by_status": _grouped_counts(
                db, Enquiry, Enquiry.status
            ),
        },
    }
