
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.roles import ENGINEER
from app.models.delivery import DeliveryQuote, OrderDelivery
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.role import Role, UserRole
from app.schemas.order import OrderCreate
from app.services.inventory_reservation_service import (
    release_order_reservations,
    reserve_inventory_for_order_item,
)


def _get_value(item, key: str):
    """Read a field from either a dictionary or an object."""
    if isinstance(item, dict):
        return item[key]

    return getattr(item, key)


def _user_is_engineer(db: Session, user_id: int) -> bool:
    """Check whether the user has the approved engineer role."""
    engineer_role = db.scalar(
        select(Role.id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(
            UserRole.user_id == user_id,
            Role.name == ENGINEER,
        )
        .limit(1)
    )

    return engineer_role is not None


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

    now = datetime.now(timezone.utc)
    expires_at = quote.expires_at

    if expires_at is not None:
        # Some database drivers return naive UTC datetimes.
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(
                tzinfo=timezone.utc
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
    )

    db.add(order)
    db.flush()

    total_revenue = Decimal("0.00")
    total_estimated_cost = Decimal("0.00")

    for product_id in sorted(quantities):
        quantity = quantities[product_id]
        product = validated_products[product_id]

        selling_price = (
            product.engineer_price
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
) -> Order:
    """
    Create an order atomically.

    If any step fails, the savepoint rolls back the order,
    delivery snapshot, quote consumption and reservations.
    """

    with db.begin_nested():
        order_id = _create_order_in_transaction(
            db,
            customer_id,
            data,
        )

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
) -> list[Order]:
    return db.scalars(
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.delivery),
        )
        .where(Order.customer_id == customer_id)
        .order_by(Order.created_at.desc(), Order.id.desc())
    ).all()


def list_all_orders(
    db: Session,
) -> list[Order]:
    return db.scalars(
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.delivery),
        )
        .order_by(Order.created_at.desc(), Order.id.desc())
    ).all()


def cancel_order(
    db: Session,
    order_id: int,
    customer_id: int | None = None,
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

        if order.payment_status != "unpaid":
            raise ValueError(
                "Only unpaid orders can be cancelled "
                "through this operation."
            )

        release_order_reservations(
            db,
            order.id,
        )

        order.status = "cancelled"
        order_id = order.id

    db.commit()

    return get_order(db, order_id)
