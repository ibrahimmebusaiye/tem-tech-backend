
import html
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.roles import ENGINEER
from app.models.delivery import DeliveryQuote, OrderDelivery
from app.models.engineer_application import EngineerApplication
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.role import Role, UserRole
from app.models.user import User
from app.schemas.order import OrderCreate
from app.services.analytics_service import record_server_event
from app.services.audit_service import record_audit_event
from app.services.cart_service import clear_cart_items_in_transaction
from app.services.inventory_reservation_service import (
    release_order_reservations,
    reserve_inventory_for_order_item,
)
from app.services.notification_service import create_notification, enqueue_email


def _get_value(item, key: str):
    """Read a required field from either a dictionary or an object."""
    if isinstance(item, dict):
        return item[key]

    return getattr(item, key)


def _get_optional_value(item, key: str, default=None):
    """Read an optional field from either a dictionary or an object."""
    if isinstance(item, dict):
        return item.get(key, default)

    return getattr(item, key, default)


def _user_is_engineer(db: Session, user_id: int) -> bool:
    """Check whether the user has the approved engineer role."""
    approved_engineer = db.scalar(
        select(EngineerApplication.id)
        .join(UserRole, UserRole.user_id == EngineerApplication.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            EngineerApplication.user_id == user_id,
            EngineerApplication.status == "approved",
            Role.name == ENGINEER,
        )
        .limit(1)
    )
    return approved_engineer is not None


def _get_valid_delivery_quote(
    db: Session,
    quote_id: int,
    customer_id: int,
) -> DeliveryQuote:
    """
    Lock and validate a delivery quote belonging to this customer.

    The row lock prevents concurrent checkouts from consuming
    the same quote.
    """

    if quote_id is None:
        raise ValueError(
            "A confirmed delivery quote is required."
        )

    quote = db.scalar(
        select(DeliveryQuote)
        .where(
            DeliveryQuote.id == quote_id,
            DeliveryQuote.customer_id == customer_id,
        )
        .with_for_update()
    )

    if quote is None:
        raise ValueError("Delivery quote not found.")

    if quote.status != "quoted":
        raise ValueError(
            "This delivery quote is not available for checkout."
        )

    now = datetime.now(UTC)
    expires_at = quote.expires_at

    if expires_at is not None:
        # Some database drivers return naive UTC datetimes.
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(
                tzinfo=UTC
            )

        if expires_at <= now:
            # Do not update the quote here. The failed checkout
            # transaction must remain free of partial changes.
            # The quote-expiry service handles status updates.
            raise ValueError(
                "This delivery quote has expired. "
                "Please request a new delivery quote."
            )

    if quote.delivery_fee is None:
        raise ValueError(
            "The delivery fee has not been confirmed."
        )

    if not quote.currency or quote.currency.upper() != "NGN":
        raise ValueError(
            "The delivery quote currency does not match "
            "the store's checkout currency."
        )

    return quote


def _create_order_in_transaction(
    db: Session,
    customer_id: int,
    data: OrderCreate,
) -> int:
    """
    Create a pending, unpaid order and reserve inventory.

    Order creation, delivery quote consumption, delivery snapshot
    creation and inventory reservations belong to one transaction.

    Physical inventory is not deducted here.
    """

    delivery_quote_id = _get_value(
        data,
        "delivery_quote_id",
    )

    delivery_quote = _get_valid_delivery_quote(
        db,
        delivery_quote_id,
        customer_id,
    )

    is_engineer = _user_is_engineer(
        db,
        customer_id,
    )

    quantities: dict[int, int] = {}

    for item in _get_value(data, "items"):
        product_id = _get_value(item, "product_id")
        quantity = _get_value(item, "quantity")

        if quantity <= 0:
            raise ValueError(
                "Order quantity must be greater than zero."
            )

        quantities[product_id] = (
            quantities.get(product_id, 0) + quantity
        )

    if not quantities:
        raise ValueError(
            "An order must contain at least one item."
        )

    # Lock products in a consistent order to reduce deadlock risk.
    validated_products = {}

    for product_id in sorted(quantities):
        product = db.scalar(
            select(Product)
            .where(
                Product.id == product_id,
                Product.is_active.is_(True),
            )
            .with_for_update()
        )

        if product is None:
            raise ValueError(
                f"Product {product_id} not found or inactive."
            )

        validated_products[product_id] = product

    order = Order(
        order_number=f"TEM-{uuid4().hex[:12].upper()}",
        customer_id=customer_id,
        status="pending",
        payment_status="unpaid",
        revenue=Decimal("0.00"),
        total_amount=Decimal("0.00"),
        cost_of_goods_sold=Decimal("0.00"),
        gross_profit=Decimal("0.00"),
        checkout_idempotency_key=_get_optional_value(data, "idempotency_key"),
    )

    db.add(order)
    db.flush()

    total_revenue = Decimal("0.00")
    total_estimated_cost = Decimal("0.00")

    for product_id in sorted(quantities):
        quantity = quantities[product_id]
        product = validated_products[product_id]

        selling_price = (
            (product.engineer_price or product.price)
            if is_engineer
            else product.price
        )

        item_revenue = selling_price * quantity

        order_item = OrderItem(
            order_id=order.id,
            product_id=product.id,
            product_name=product.name,
            sku=product.sku,
            quantity=quantity,
            unit_price=selling_price,
            revenue=item_revenue,
            cost_of_goods_sold=Decimal("0.00"),
            gross_profit=Decimal("0.00"),
        )

        db.add(order_item)
        db.flush()

        reservations = reserve_inventory_for_order_item(
            db,
            order_item.id,
        )

        estimated_item_cost = sum(
            (
                reservation.unit_cost * reservation.quantity
                for reservation in reservations
            ),
            Decimal("0.00"),
        )

        order_item.cost_of_goods_sold = estimated_item_cost
        order_item.gross_profit = (
            item_revenue - estimated_item_cost
        )

        total_revenue += item_revenue
        total_estimated_cost += estimated_item_cost

    delivery_fee = delivery_quote.delivery_fee

    order.revenue = total_revenue
    order.total_amount = total_revenue + delivery_fee
    order.cost_of_goods_sold = total_estimated_cost
    order.gross_profit = (
        total_revenue - total_estimated_cost
    )

    # Preserve delivery information independently of the quote.
    order_delivery = OrderDelivery(
        order_id=order.id,
        delivery_quote_id=delivery_quote.id,
        dispatch_location_id=delivery_quote.dispatch_location_id,
        delivery_zone_id=delivery_quote.delivery_zone_id,
        pickup_point_id=delivery_quote.pickup_point_id,

        dispatch_location_name=(
            delivery_quote.dispatch_location_name
        ),
        dispatch_address_line=(
            delivery_quote.dispatch_address_line
        ),
        dispatch_city=delivery_quote.dispatch_city,
        dispatch_state=delivery_quote.dispatch_state,

        pickup_point_name=delivery_quote.pickup_point_name,
        pickup_point_address=delivery_quote.pickup_point_address,
        pickup_point_city=delivery_quote.pickup_point_city,
        pickup_point_state=delivery_quote.pickup_point_state,

        delivery_method=delivery_quote.delivery_method,
        pricing_method=delivery_quote.pricing_method,
        status="pending",

        recipient_name=delivery_quote.recipient_name,
        recipient_phone=delivery_quote.recipient_phone,
        address_line=delivery_quote.address_line,
        area=delivery_quote.area,
        city=delivery_quote.city,
        lga=delivery_quote.lga,
        state=delivery_quote.state,
        country=delivery_quote.country,
        delivery_instructions=(
            delivery_quote.delivery_instructions
        ),

        destination_latitude=(
            delivery_quote.destination_latitude
        ),
        destination_longitude=(
            delivery_quote.destination_longitude
        ),
        route_distance_km=delivery_quote.route_distance_km,

        delivery_fee=delivery_fee,
        currency=delivery_quote.currency,
    )

    db.add(order_delivery)

    # Consume the quote in the same transaction as the order.
    delivery_quote.status = "used"

    db.flush()

    return order.id


def create_order(
    db: Session,
    customer_id: int,
    data: OrderCreate,
    *,
    clear_cart_user_id: int | None = None,
) -> Order:
    """Create an order atomically; optionally consume a locked server cart."""
    idempotency_key = _get_optional_value(data, "idempotency_key")
    if idempotency_key:
        existing = db.scalar(select(Order).where(Order.checkout_idempotency_key == idempotency_key))
        if existing is not None:
            if existing.customer_id != customer_id:
                raise ValueError("Checkout idempotency key has already been used.")
            return get_order(db, existing.id)

    order_id = None
    try:
        with db.begin_nested():
            if clear_cart_user_id is not None:
                if clear_cart_user_id != customer_id:
                    raise PermissionError("Cart ownership mismatch.")
                clear_cart_items_in_transaction(db, customer_id, [
                    {"product_id": _get_value(item, "product_id"), "quantity": _get_value(item, "quantity")}
                    for item in _get_value(data, "items")
                ])
            order_id = _create_order_in_transaction(db, customer_id, data)
            created_order = db.get(Order, order_id)
            if created_order is not None:
                record_audit_event(
                    db,
                    actor_user_id=customer_id,
                    action="order.created",
                    entity_type="order",
                    entity_id=order_id,
                    details={"order_number": created_order.order_number, "total_amount": str(created_order.total_amount), "item_count": len(_get_value(data, "items"))},
                )
                record_server_event(db, "order_created", "/checkout", user_id=customer_id, order_id=order_id, metadata={"order_number": created_order.order_number})
                create_notification(db, customer_id, "order_created", "Order received", f"Your order {created_order.order_number} has been received and is awaiting payment.", {"order_id": order_id, "order_number": created_order.order_number, "status": created_order.status})
                customer = db.get(User, customer_id)
                if customer is not None:
                    safe_order_number = html.escape(created_order.order_number)
                    enqueue_email(db, customer.email, f"TEM-TECH order received — {created_order.order_number}", f"Your order {created_order.order_number} has been received and is awaiting payment.", f"<p>Your order <strong>{safe_order_number}</strong> has been received and is awaiting payment.</p>")
    except IntegrityError:
        db.rollback()
        if idempotency_key:
            existing = db.scalar(select(Order).where(Order.checkout_idempotency_key == idempotency_key))
            if existing is not None and existing.customer_id == customer_id:
                return get_order(db, existing.id)
        raise ValueError("Checkout could not be completed because this request conflicts with an existing order.")

    db.commit()
    return get_order(db, order_id)


def get_order(
    db: Session,
    order_id: int,
) -> Order | None:
    return db.scalar(
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.delivery),
        )
        .where(Order.id == order_id)
    )


def list_customer_orders(
    db: Session,
    customer_id: int,
    skip: int = 0,
    limit: int = 50,
) -> list[Order]:
    return db.scalars(
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.delivery),
        )
        .where(Order.customer_id == customer_id)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .offset(skip)
        .limit(limit)
    ).all()


def list_all_orders(
    db: Session,
    skip: int = 0,
    limit: int = 50,
) -> list[Order]:
    return db.scalars(
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.delivery),
        )
        .order_by(Order.created_at.desc(), Order.id.desc())
        .offset(skip)
        .limit(limit)
    ).all()


def cancel_order(
    db: Session,
    order_id: int,
    customer_id: int | None = None,
    actor_user_id: int | None = None,
) -> Order | None:
    with db.begin_nested():
        order = db.scalar(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.id == order_id)
            .with_for_update()
        )

        if order is None:
            return None

        if (
            customer_id is not None
            and order.customer_id != customer_id
        ):
            raise PermissionError(
                "You cannot cancel another customer's order."
            )

        if order.status == "cancelled":
            raise ValueError(
                "This order has already been cancelled."
            )

        if order.status != "pending":
            raise ValueError(
                "Only pending orders can be cancelled."
            )

        if order.payment_status not in {"unpaid", "failed"}:
            raise ValueError(
                "Only unpaid or failed-payment orders can be cancelled "
                "through this operation."
            )

        release_order_reservations(
            db,
            order.id,
        )

        order.status = "cancelled"
        order_id = order.id
        record_audit_event(
            db,
            actor_user_id=actor_user_id or customer_id,
            action="order.cancelled",
            entity_type="order",
            entity_id=order.id,
            details={"previous_status": "pending"},
        )
        create_notification(db, order.customer_id, "order_cancelled", "Order cancelled", f"Your order {order.order_number} has been cancelled.", {"order_id": order.id, "order_number": order.order_number})

    db.commit()

    return get_order(db, order_id)


ORDER_STATUS_TRANSITIONS = {
    "confirmed": {"processing"},
    "processing": {"ready_for_dispatch"},
    "ready_for_dispatch": {"dispatched"},
    "dispatched": {"delivered"},
}


def transition_order_status(
    db: Session,
    order_id: int,
    new_status: str,
    actor_user_id: int,
    note: str | None = None,
) -> Order:
    """Apply an allowed, audited fulfilment transition."""
    from datetime import datetime
    from uuid import uuid4

    from sqlalchemy import func

    from app.models.delivery import DeliveryTrackingEvent
    from app.models.order import OrderItemBatchAllocation

    allowed_statuses = {"processing", "ready_for_dispatch", "dispatched", "delivered"}
    if new_status not in allowed_statuses:
        raise ValueError("Unsupported order status transition.")

    order = db.scalar(
        select(Order).options(selectinload(Order.items), selectinload(Order.delivery))
        .where(Order.id == order_id).with_for_update()
    )
    if order is None:
        raise LookupError("Order not found.")
    if new_status not in ORDER_STATUS_TRANSITIONS.get(order.status, set()):
        raise ValueError(f"Order cannot move from {order.status} to {new_status}.")
    if order.payment_status not in {"paid", "partially_refunded"}:
        raise ValueError("Only orders with a verified payment balance can enter fulfilment.")

    if new_status == "processing":
        for item in order.items:
            allocated = db.scalar(
                select(func.coalesce(func.sum(OrderItemBatchAllocation.quantity), 0))
                .where(OrderItemBatchAllocation.order_item_id == item.id)
            ) or 0
            if int(allocated) != item.quantity:
                raise ValueError("Inventory has not been committed for every order item.")

    now = datetime.now(UTC)
    if order.delivery is None:
        raise ValueError("Delivery snapshot is missing; order cannot progress.")
    delivery_status = {
        "processing": "preparing",
        "ready_for_dispatch": "ready_for_dispatch",
        "dispatched": "dispatched",
        "delivered": "delivered",
    }[new_status]
    order.status = new_status
    order.delivery.status = delivery_status
    if new_status == "dispatched":
        order.delivery.dispatched_at = now
        if not order.delivery.tracking_reference:
            order.delivery.tracking_reference = f"TEMTRK-{uuid4().hex.upper()}"
    if new_status == "delivered":
        order.delivery.delivered_at = now

    db.add(DeliveryTrackingEvent(
        order_delivery_id=order.delivery.id,
        status=delivery_status,
        message=(note or f"Order status updated to {new_status.replace('_', ' ')}.")[:1000],
        is_customer_visible=True,
        created_by_id=actor_user_id,
    ))
    status_message = f"Your order {order.order_number} is now {new_status.replace('_', ' ')}."
    create_notification(db, order.customer_id, "order_status", "Order status updated", status_message, {"order_id": order.id, "order_number": order.order_number, "status": new_status})
    customer = db.get(User, order.customer_id)
    if customer is not None:
        safe_message = html.escape(status_message)
        enqueue_email(db, customer.email, f"TEM-TECH order update — {order.order_number}", status_message, f"<p>{safe_message}</p>")
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action="order.status_transitioned",
        entity_type="order",
        entity_id=order.id,
        details={"new_status": new_status, "delivery_status": delivery_status},
    )
    db.commit()
    return get_order(db, order.id)
