from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.roles import CUSTOMER, ENGINEER
from app.models.contact_message import ContactMessage
from app.models.engineer_application import EngineerApplication
from app.models.enquiry import Enquiry
from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation
from app.models.notification import Notification
from app.models.order import Order
from app.models.payment import PaymentTransaction
from app.models.product import Product
from app.models.repair_request import RepairRequest
from app.models.role import Role, UserRole
from app.models.user import User
from app.services.analytics_service import get_analytics_overview
from app.services.reporting_service import get_finance_report


def user_roles(db: Session, user_id: int) -> set[str]:
    return set(db.scalars(select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)).all())


def require_exact_dashboard_role(db: Session, user: User, expected: str) -> set[str]:
    roles = user_roles(db, user.id)
    if expected not in roles:
        raise PermissionError("This dashboard is not available for your account role.")
    privileged = {"staff", "manager", "admin", "super_admin"}
    if expected in privileged and roles.intersection(privileged) != {expected}:
        raise PermissionError("Your account has an incompatible privileged role assignment.")
    return roles


def _unread_notifications(db: Session, user_id: int) -> int:
    return int(db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user_id, Notification.read_at.is_(None))) or 0)


def get_customer_dashboard(db: Session, user: User) -> dict:
    roles = user_roles(db, user.id)
    if not roles.intersection({CUSTOMER, ENGINEER}):
        raise PermissionError("Customer dashboard is not available for this account.")
    status_rows = db.execute(select(Order.status, func.count(Order.id)).where(Order.customer_id == user.id).group_by(Order.status)).all()
    payments_total = db.scalar(select(func.coalesce(func.sum(PaymentTransaction.amount), 0)).where(PaymentTransaction.customer_id == user.id, PaymentTransaction.status.in_(["success", "partially_refunded", "refunded"]))) or 0
    recent = db.scalars(select(Order).where(Order.customer_id == user.id).order_by(Order.created_at.desc(), Order.id.desc()).limit(5)).all()
    return {
        "orders_total": int(sum(count for _, count in status_rows)),
        "orders_by_status": {status: int(count) for status, count in status_rows},
        "verified_payment_total": payments_total,
        "unread_notifications": _unread_notifications(db, user.id),
        "recent_orders": [{"id": item.id, "order_number": item.order_number, "status": item.status, "payment_status": item.payment_status, "total_amount": item.total_amount, "created_at": item.created_at} for item in recent],
    }


def get_engineer_dashboard(db: Session, user: User) -> dict:
    roles = user_roles(db, user.id)
    if ENGINEER not in roles:
        raise PermissionError("Engineer dashboard is not available for this account.")
    application = db.scalar(select(EngineerApplication).where(EngineerApplication.user_id == user.id).order_by(EngineerApplication.created_at.desc(), EngineerApplication.id.desc()).limit(1))
    if application is None or application.status != "approved":
        raise PermissionError("Engineer dashboard requires an approved engineer application.")
    result = get_customer_dashboard(db, user)
    result["engineer_status"] = application.status
    result["engineer_price_access"] = True
    return result


def get_staff_dashboard(db: Session, user: User) -> dict:
    require_exact_dashboard_role(db, user, "staff")
    active_order_count = db.scalar(select(func.count(Order.id)).where(Order.status.in_(["confirmed", "processing", "ready_for_dispatch"]))) or 0
    assigned_enquiries = db.scalar(select(func.count(Enquiry.id)).where(Enquiry.assigned_to_id == user.id, Enquiry.status.notin_(["resolved", "closed"]))) or 0
    unassigned_enquiries = db.scalar(select(func.count(Enquiry.id)).where(Enquiry.assigned_to_id.is_(None), Enquiry.status.notin_(["resolved", "closed"]))) or 0
    applications_to_screen = db.scalar(select(func.count(EngineerApplication.id)).where(EngineerApplication.status.in_(["pending", "under_review"]))) or 0
    open_repairs = db.scalar(select(func.count(RepairRequest.id)).where(RepairRequest.status.in_(["submitted", "reviewing", "awaiting_device", "in_repair"]))) or 0
    open_contact_messages = db.scalar(select(func.count(ContactMessage.id)).where(ContactMessage.status.in_(["open", "in_progress"]))) or 0
    return {
        "orders_awaiting_operations": int(active_order_count),
        "assigned_open_enquiries": int(assigned_enquiries),
        "unassigned_open_enquiries": int(unassigned_enquiries),
        "engineer_applications_to_screen": int(applications_to_screen),
        "open_repair_requests": int(open_repairs),
        "open_contact_messages": int(open_contact_messages),
        "unread_notifications": _unread_notifications(db, user.id),
    }


def _low_stock_product_count(db: Session) -> int:
    now = func.now()
    batch_totals = select(InventoryBatch.product_id.label("product_id"), func.coalesce(func.sum(InventoryBatch.quantity_remaining), 0).label("physical")).group_by(InventoryBatch.product_id).subquery()
    reservation_totals = select(InventoryReservation.inventory_batch_id.label("batch_id"), func.coalesce(func.sum(InventoryReservation.quantity), 0).label("reserved")).where(InventoryReservation.status == "active", InventoryReservation.expires_at > now).group_by(InventoryReservation.inventory_batch_id).subquery()
    reserved_by_product = select(InventoryBatch.product_id.label("product_id"), func.coalesce(func.sum(reservation_totals.c.reserved), 0).label("reserved")).join(reservation_totals, reservation_totals.c.batch_id == InventoryBatch.id).group_by(InventoryBatch.product_id).subquery()
    return int(db.scalar(select(func.count(Product.id)).outerjoin(batch_totals, batch_totals.c.product_id == Product.id).outerjoin(reserved_by_product, reserved_by_product.c.product_id == Product.id).where(Product.is_active.is_(True), (func.coalesce(batch_totals.c.physical, 0) - func.coalesce(reserved_by_product.c.reserved, 0)) <= Product.low_stock_threshold)) or 0)


def get_manager_dashboard(db: Session, user: User) -> dict:
    require_exact_dashboard_role(db, user, "manager")
    result = get_staff_dashboard_base(db, user)
    result.update({
        "low_stock_products": _low_stock_product_count(db),
        "orders_total": int(db.scalar(select(func.count(Order.id))) or 0),
        "products_total": int(db.scalar(select(func.count(Product.id))) or 0),
        "finance_summary": get_finance_report(db, date_from=datetime.now(UTC) - timedelta(days=30)),
        "analytics_summary": get_analytics_overview(db, days=30),
    })
    return result


def get_staff_dashboard_base(db: Session, user: User) -> dict:
    # Shared operational counters, without applying the Staff-only role gate.
    active_order_count = db.scalar(select(func.count(Order.id)).where(Order.status.in_(["confirmed", "processing", "ready_for_dispatch"]))) or 0
    assigned_enquiries = db.scalar(select(func.count(Enquiry.id)).where(Enquiry.assigned_to_id == user.id, Enquiry.status.notin_(["resolved", "closed"]))) or 0
    unassigned_enquiries = db.scalar(select(func.count(Enquiry.id)).where(Enquiry.assigned_to_id.is_(None), Enquiry.status.notin_(["resolved", "closed"]))) or 0
    applications_to_screen = db.scalar(select(func.count(EngineerApplication.id)).where(EngineerApplication.status.in_(["pending", "under_review"]))) or 0
    open_repairs = db.scalar(select(func.count(RepairRequest.id)).where(RepairRequest.status.in_(["submitted", "reviewing", "awaiting_device", "in_repair"]))) or 0
    open_contact_messages = db.scalar(select(func.count(ContactMessage.id)).where(ContactMessage.status.in_(["open", "in_progress"]))) or 0
    return {
        "orders_awaiting_operations": int(active_order_count),
        "assigned_open_enquiries": int(assigned_enquiries),
        "unassigned_open_enquiries": int(unassigned_enquiries),
        "engineer_applications_to_screen": int(applications_to_screen),
        "open_repair_requests": int(open_repairs),
        "open_contact_messages": int(open_contact_messages),
        "unread_notifications": _unread_notifications(db, user.id),
    }


def get_admin_dashboard(db: Session, user: User) -> dict:
    require_exact_dashboard_role(db, user, "admin")
    result = get_staff_dashboard_base(db, user)
    result.update({
        "users_total": int(db.scalar(select(func.count(User.id))) or 0),
        "orders_total": int(db.scalar(select(func.count(Order.id))) or 0),
        "products_total": int(db.scalar(select(func.count(Product.id))) or 0),
        "low_stock_products": _low_stock_product_count(db),
        "finance_summary": get_finance_report(db, date_from=datetime.now(UTC) - timedelta(days=30)),
        "analytics_summary": get_analytics_overview(db, days=30),
    })
    return result
