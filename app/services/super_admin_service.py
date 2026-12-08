from datetime import UTC, datetime, timedelta

from sqlalchemy import case, distinct, func, select
from sqlalchemy.orm import Session

from app.models.contact_message import ContactMessage
from app.models.engineer_application import EngineerApplication
from app.models.enquiry import Enquiry
from app.models.order import Order
from app.models.product import Product
from app.models.repair_request import RepairRequest
from app.models.role import Role, UserRole
from app.models.user import User
from app.services.analytics_service import get_analytics_overview
from app.services.dashboard_service import _low_stock_product_count
from app.services.reporting_service import get_finance_report


def _grouped_counts(db: Session, model, column) -> dict:
    rows = db.execute(
        select(column, func.count()).select_from(model).group_by(column).order_by(column)
    ).all()
    return {str(value): int(count) for value, count in rows}


def get_super_admin_overview(db: Session) -> dict:
    """Use bounded aggregate queries rather than issuing a query per counter."""
    user_totals = db.execute(
        select(
            func.count(User.id),
            func.coalesce(func.sum(case((User.is_active.is_(True), 1), else_=0)), 0),
            func.coalesce(func.sum(case((User.is_active.is_(False), 1), else_=0)), 0),
            func.coalesce(func.sum(case((User.is_email_verified.is_(True), 1), else_=0)), 0),
            func.coalesce(func.sum(case((User.is_email_verified.is_(False), 1), else_=0)), 0),
        )
    ).one()

    role_rows = db.execute(
        select(Role.name, func.count(distinct(UserRole.user_id)))
        .outerjoin(UserRole, UserRole.role_id == Role.id)
        .group_by(Role.name)
        .order_by(Role.name)
    ).all()

    product_totals = db.execute(
        select(
            func.count(Product.id),
            func.coalesce(func.sum(case((Product.is_active.is_(True), 1), else_=0)), 0),
            func.coalesce(func.sum(case((Product.is_active.is_(False), 1), else_=0)), 0),
        )
    ).one()

    return {
        "users": {
            "total": int(user_totals[0] or 0),
            "active": int(user_totals[1] or 0),
            "inactive": int(user_totals[2] or 0),
            "verified": int(user_totals[3] or 0),
            "unverified": int(user_totals[4] or 0),
            "by_role": {role: int(count) for role, count in role_rows},
        },
        "orders": {
            "total": int(db.scalar(select(func.count(Order.id))) or 0),
            "by_status": _grouped_counts(db, Order, Order.status),
            "by_payment_status": _grouped_counts(db, Order, Order.payment_status),
        },
        "products": {
            "total": int(product_totals[0] or 0),
            "active": int(product_totals[1] or 0),
            "inactive": int(product_totals[2] or 0),
        },
        "engineer_applications": {
            "total": int(db.scalar(select(func.count(EngineerApplication.id))) or 0),
            "by_status": _grouped_counts(db, EngineerApplication, EngineerApplication.status),
        },
        "enquiries": {
            "total": int(db.scalar(select(func.count(Enquiry.id))) or 0),
            "by_status": _grouped_counts(db, Enquiry, Enquiry.status),
        },
        "repair_requests": {
            "total": int(db.scalar(select(func.count(RepairRequest.id))) or 0),
            "by_status": _grouped_counts(db, RepairRequest, RepairRequest.status),
        },
        "contact_messages": {
            "total": int(db.scalar(select(func.count(ContactMessage.id))) or 0),
            "by_status": _grouped_counts(db, ContactMessage, ContactMessage.status),
        },
        "inventory": {"low_stock_products": _low_stock_product_count(db)},
        "finance_summary": get_finance_report(db, date_from=datetime.now(UTC) - timedelta(days=30)),
        "analytics_summary": get_analytics_overview(db, days=30),
    }
