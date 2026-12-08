
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.delivery import OrderDelivery
from app.models.expense import Expense
from app.models.inventory_batch import InventoryBatch
from app.models.inventory_movement import InventoryMovement
from app.models.inventory_reservation import InventoryReservation
from app.models.order import Order
from app.models.payment import PaymentRefund, PaymentTransaction
from app.models.product import Product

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


def get_inventory_report(
    db: Session,
    offset: int = 0,
    limit: int = 50,
) -> dict:
    now = datetime.now(UTC)

    # Aggregate received and remaining stock per product.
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

    # Reservations that are still active and have not expired.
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

    # Reservations whose expiry time has passed but whose status
    # is still active because they have not yet been released.
    expired_reservation_stats = (
        db.query(
            InventoryBatch.product_id.label("product_id"),
            func.coalesce(
                func.sum(InventoryReservation.quantity),
                0,
            ).label("expired_reserved_quantity"),
        )
        .join(
            InventoryReservation,
            InventoryReservation.inventory_batch_id == InventoryBatch.id,
        )
        .filter(
            InventoryReservation.status == "active",
            InventoryReservation.expires_at <= now,
        )
        .group_by(InventoryBatch.product_id)
        .subquery()
    )

    # Aggregate stock movements per product.
    movement_stats = (
        db.query(
            InventoryMovement.product_id.label("product_id"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            InventoryMovement.movement_type == "sale",
                            -InventoryMovement.quantity_delta,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("quantity_sold"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            InventoryMovement.movement_type == "adjustment",
                            -InventoryMovement.quantity_delta,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("quantity_adjusted"),
        )
        .group_by(InventoryMovement.product_id)
        .subquery()
    )

    # Retrieve paginated product-level inventory information.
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
            func.coalesce(
                expired_reservation_stats.c.expired_reserved_quantity,
                0,
            ).label("expired_reserved_quantity"),
            func.coalesce(
                movement_stats.c.quantity_sold,
                0,
            ).label("quantity_sold"),
            func.coalesce(
                movement_stats.c.quantity_adjusted,
                0,
            ).label("quantity_adjusted"),
        )
        .outerjoin(
            batch_stats,
            batch_stats.c.product_id == Product.id,
        )
        .outerjoin(
            reservation_stats,
            reservation_stats.c.product_id == Product.id,
        )
        .outerjoin(
            expired_reservation_stats,
            expired_reservation_stats.c.product_id == Product.id,
        )
        .outerjoin(
            movement_stats,
            movement_stats.c.product_id == Product.id,
        )
        .order_by(Product.name.asc(), Product.id.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    products = []

    for row in rows:
        quantity_received = int(row.quantity_received)
        quantity_remaining = int(row.quantity_remaining)
        active_reserved = int(row.active_reserved_quantity)
        expired_reserved = int(row.expired_reserved_quantity)
        quantity_sold = int(row.quantity_sold)
        quantity_adjusted = int(row.quantity_adjusted)

        products.append(
    		{
        		"product_id": row.id,
        		"product_name": row.name,
        		"sku": row.sku,
        		"quantity_received": quantity_received,
        		"quantity_remaining": quantity_remaining,
        		"active_reserved_quantity": active_reserved,
        		"expired_reserved_quantity": expired_reserved,
        		"stock_deducted_not_sales": expired_reserved,
        		"quantity_sold": quantity_sold,
     			"quantity_adjusted": quantity_adjusted,
    	    		"stock_deducted_total": (
            			quantity_received - quantity_remaining
        		),
    		}
	)

    # Calculate totals across all products, not just the current page.
    # Each subquery has one row per product, preventing duplicate
    # totals when the aggregates are joined together.
    totals = (
        db.query(
            func.count(Product.id),
            func.coalesce(
                func.sum(batch_stats.c.quantity_received),
                0,
            ),
            func.coalesce(
                func.sum(batch_stats.c.quantity_remaining),
                0,
            ),
            func.coalesce(
                func.sum(reservation_stats.c.active_reserved_quantity),
                0,
            ),
            func.coalesce(
                func.sum(movement_stats.c.quantity_sold),
                0,
            ),
            func.coalesce(
                func.sum(movement_stats.c.quantity_adjusted),
                0,
            ),
            func.coalesce(
                func.sum(expired_reservation_stats.c.expired_reserved_quantity),
                0,
            ),
        )
        .select_from(Product)
        .outerjoin(
            batch_stats,
            batch_stats.c.product_id == Product.id,
        )
        .outerjoin(
            reservation_stats,
            reservation_stats.c.product_id == Product.id,
        )
        .outerjoin(
            expired_reservation_stats,
            expired_reservation_stats.c.product_id == Product.id,
        )
        .outerjoin(
            movement_stats,
            movement_stats.c.product_id == Product.id,
        )
        .one()
    )

    return {
        "offset": offset,
        "limit": limit,
        "total_products": int(totals[0] or 0),
        "total_quantity_received": int(totals[1] or 0),
        "total_quantity_remaining": int(totals[2] or 0),
        "total_active_reserved_quantity": int(totals[3] or 0),
        "total_quantity_sold": int(totals[4] or 0),
        "total_quantity_adjusted": int(totals[5] or 0),
        "total_stock_deducted": int(
            (totals[1] or 0) - (totals[2] or 0)
        ),
        "total_stock_deducted_not_sales": int(totals[6] or 0),
        "products": products,
    }


def get_finance_report(
    db: Session,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> dict:
    now = datetime.now(UTC)
    period_start = date_from or (now - timedelta(days=30))
    period_end = date_to or now

    if period_start.tzinfo is None:
        period_start = period_start.replace(tzinfo=UTC)

    if period_end.tzinfo is None:
        period_end = period_end.replace(tzinfo=UTC)

    if period_start > period_end:
        raise ValueError("date_from cannot be later than date_to.")

    order_rows = (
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
        .filter(
            Order.created_at >= period_start,
            Order.created_at <= period_end,
        )
        .group_by(Order.payment_status)
        .all()
    )

    breakdown = []
    paid_orders = 0
    paid_product_value = ZERO
    paid_delivery_value = ZERO
    paid_total_value = ZERO

    for row in order_rows:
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

    payment_period = (
        PaymentTransaction.created_at >= period_start,
        PaymentTransaction.created_at <= period_end,
    )

    verified_payment_count = (
        db.query(func.count(PaymentTransaction.id))
        .filter(
            *payment_period,
            PaymentTransaction.status.in_(
                ["success", "partially_refunded", "refunded"]
            ),
        )
        .scalar()
        or 0
    )

    verified_payment_total = (
        db.query(
            func.coalesce(
                func.sum(PaymentTransaction.amount),
                ZERO,
            )
        )
        .filter(
            *payment_period,
            PaymentTransaction.status.in_(
                ["success", "partially_refunded", "refunded"]
            ),
        )
        .scalar()
        or ZERO
    )

    processed_refund_total = (
        db.query(
            func.coalesce(
                func.sum(PaymentRefund.amount),
                ZERO,
            )
        )
        .filter(
            PaymentRefund.created_at >= period_start,
            PaymentRefund.created_at <= period_end,
            PaymentRefund.status == "processed",
        )
        .scalar()
        or ZERO
    )

    paid_order_cost_of_goods_sold = (
        db.query(
            func.coalesce(
                func.sum(Order.cost_of_goods_sold),
                ZERO,
            )
        )
        .filter(
            Order.created_at >= period_start,
            Order.created_at <= period_end,
            Order.payment_status.in_(
                ["paid", "partially_refunded", "refunded"]
            ),
            Order.status != "cancelled",
        )
        .scalar()
        or ZERO
    )

    paid_order_gross_profit = (
        db.query(
            func.coalesce(
                func.sum(Order.gross_profit),
                ZERO,
            )
        )
        .filter(
            Order.created_at >= period_start,
            Order.created_at <= period_end,
            Order.payment_status.in_(
                ["paid", "partially_refunded", "refunded"]
            ),
            Order.status != "cancelled",
        )
        .scalar()
        or ZERO
    )

    recorded_expenses = (
        db.query(
            func.coalesce(
                func.sum(Expense.amount),
                ZERO,
            )
        )
        .filter(
            Expense.expense_date >= period_start.date(),
            Expense.expense_date <= period_end.date(),
            Expense.status == "recorded",
            Expense.currency == "NGN",
        )
        .scalar()
        or ZERO
    )

    verified_payment_total = Decimal(verified_payment_total or ZERO)
    processed_refund_total = Decimal(processed_refund_total or ZERO)
    paid_order_cost_of_goods_sold = Decimal(
        paid_order_cost_of_goods_sold or ZERO
    )
    paid_order_gross_profit = Decimal(paid_order_gross_profit or ZERO)
    recorded_expenses = Decimal(recorded_expenses or ZERO)

    return {
        "date_from": period_start,
        "date_to": period_end,
        "payment_verification_available": settings.PAYMENTS_ENABLED,
        "orders_marked_paid": paid_orders,
        "product_value_marked_paid": paid_product_value,
        "delivery_fee_value_marked_paid": paid_delivery_value,
        "total_order_value_marked_paid": paid_total_value,
        "verified_payment_count": int(verified_payment_count),
        "verified_payment_total": verified_payment_total,
        "processed_refund_total": processed_refund_total,
        "net_verified_receipts": (
            verified_payment_total - processed_refund_total
        ),
        "paid_order_cost_of_goods_sold": paid_order_cost_of_goods_sold,
        "paid_order_gross_profit": paid_order_gross_profit,
        "recorded_expenses": recorded_expenses,
        "operating_result_before_refunds": (
            paid_order_gross_profit - recorded_expenses
        ),
        "payment_status_breakdown": breakdown,
        "data_note": (
            "Financial figures cover the selected order/payment period. "
            "Verified receipts are based on successful provider verification; "
            "processed refunds are deducted from receipts. Gross profit and "
            "operating result are pre-refund adjustments because physical "
            "return/restock disposition is not yet automated. Expense totals "
            "include NGN records only."
        ),
    }
