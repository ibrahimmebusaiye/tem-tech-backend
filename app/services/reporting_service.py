from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.order import Order
from app.models.delivery import OrderDelivery
from app.models.product import Product
from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation


ZERO = Decimal("0.00")


def get_order_report(
    db: Session,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> dict:
    query = db.query(Order)

    if date_from:
        query = query.filter(Order.created_at >= date_from)

    if date_to:
        query = query.filter(Order.created_at <= date_to)

    total_orders = query.count()

    order_status_rows = (
        query.with_entities(
            Order.status,
            func.count(Order.id),
        )
        .group_by(Order.status)
        .all()
    )

    payment_status_rows = (
        query.with_entities(
            Order.payment_status,
            func.count(Order.id),
        )
        .group_by(Order.payment_status)
        .all()
    )

    return {
        "date_from": date_from,
        "date_to": date_to,
        "total_orders": total_orders,
        "order_statuses": [
            {
                "status": status,
                "count": count,
            }
            for status, count in order_status_rows
        ],
        "payment_statuses": [
            {
                "payment_status": payment_status,
                "count": count,
            }
            for payment_status, count in payment_status_rows
        ],
    }


def get_inventory_report(db: Session) -> dict:
    now = datetime.now(timezone.utc)

    batch_stats = (
        db.query(
            InventoryBatch.product_id.label("product_id"),
            func.coalesce(
                func.sum(InventoryBatch.quantity_received),
                0,
            ).label("quantity_received"),
            func.coalesce(
                func.sum(InventoryBatch.quantity_remaining),
                0,
            ).label("quantity_remaining"),
        )
        .group_by(InventoryBatch.product_id)
        .subquery()
    )

    reservation_stats = (
        db.query(
            InventoryBatch.product_id.label("product_id"),
            func.coalesce(
                func.sum(InventoryReservation.quantity),
                0,
            ).label("active_reserved_quantity"),
        )
        .join(
            InventoryReservation,
            InventoryReservation.inventory_batch_id == InventoryBatch.id,
        )
        .filter(
            InventoryReservation.status == "active",
            InventoryReservation.expires_at > now,
        )
        .group_by(InventoryBatch.product_id)
        .subquery()
    )

    rows = (
        db.query(
            Product.id,
            Product.name,
            Product.sku,
            func.coalesce(
                batch_stats.c.quantity_received,
                0,
            ).label("quantity_received"),
            func.coalesce(
                batch_stats.c.quantity_remaining,
                0,
            ).label("quantity_remaining"),
            func.coalesce(
                reservation_stats.c.active_reserved_quantity,
                0,
            ).label("active_reserved_quantity"),
        )
        .outerjoin(
            batch_stats,
            batch_stats.c.product_id == Product.id,
        )
        .outerjoin(
            reservation_stats,
            reservation_stats.c.product_id == Product.id,
        )
        .all()
    )

    products = []

    for row in rows:
        quantity_received = int(row.quantity_received)
        quantity_remaining = int(row.quantity_remaining)
        active_reserved = int(row.active_reserved_quantity)

        products.append(
            {
                "product_id": row.id,
                "product_name": row.name,
                "sku": row.sku,
                "quantity_received": quantity_received,
                "quantity_remaining": quantity_remaining,
                "active_reserved_quantity": active_reserved,
                "stock_deducted_not_sales": (
                    quantity_received - quantity_remaining
                ),
            }
        )

    return {
        "total_products": len(products),
        "total_quantity_received": sum(
            item["quantity_received"] for item in products
        ),
        "total_quantity_remaining": sum(
            item["quantity_remaining"] for item in products
        ),
        "total_active_reserved_quantity": sum(
            item["active_reserved_quantity"] for item in products
        ),
        "total_stock_deducted_not_sales": sum(
            item["stock_deducted_not_sales"] for item in products
        ),
        "products": products,
    }


def get_finance_report(db: Session) -> dict:
    rows = (
        db.query(
            Order.payment_status,
            func.count(Order.id).label("order_count"),
            func.coalesce(
                func.sum(Order.revenue),
                ZERO,
            ).label("product_value"),
            func.coalesce(
                func.sum(OrderDelivery.delivery_fee),
                ZERO,
            ).label("delivery_fee_value"),
            func.coalesce(
                func.sum(Order.total_amount),
                ZERO,
            ).label("total_value"),
        )
        .outerjoin(
            OrderDelivery,
            OrderDelivery.order_id == Order.id,
        )
        .group_by(Order.payment_status)
        .all()
    )

    breakdown = []

    paid_orders = 0
    paid_product_value = ZERO
    paid_delivery_value = ZERO
    paid_total_value = ZERO

    for row in rows:
        product_value = Decimal(row.product_value or ZERO)
        delivery_value = Decimal(row.delivery_fee_value or ZERO)
        total_value = Decimal(row.total_value or ZERO)

        breakdown.append(
            {
                "payment_status": row.payment_status,
                "order_count": row.order_count,
                "order_product_value": product_value,
                "order_delivery_fee_value": delivery_value,
                "order_total_value": total_value,
            }
        )

        if row.payment_status == "paid":
            paid_orders = row.order_count
            paid_product_value = product_value
            paid_delivery_value = delivery_value
            paid_total_value = total_value

    return {
        "payment_verification_available": False,
        "orders_marked_paid": paid_orders,
        "product_value_marked_paid": paid_product_value,
        "delivery_fee_value_marked_paid": paid_delivery_value,
        "total_order_value_marked_paid": paid_total_value,
        "payment_status_breakdown": breakdown,
        "data_note": (
            "These figures reflect payment statuses stored in the database. "
            "Automated payment verification is not yet implemented. "
            "Orders marked as paid must not be treated as independently "
            "verified receipts until payment verification is integrated."
        ),
    }