
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.system_setting import SystemSetting


RESERVATION_SETTING_KEY = "inventory_reservation_minutes"


def _get_utc_now(now: datetime | None = None) -> datetime:
    """Return a timezone-aware UTC timestamp."""
    if now is None:
        return datetime.now(timezone.utc)

    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)

    return now.astimezone(timezone.utc)


def get_reservation_duration_minutes(db: Session) -> int:
    """Read and validate the reservation duration from system settings."""

    value = db.scalar(
        select(SystemSetting.value).where(
            SystemSetting.key == RESERVATION_SETTING_KEY
        )
    )

    if value is None:
        raise RuntimeError(
            "The inventory reservation setting has not been configured."
        )

    try:
        minutes = int(value)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(
            "The inventory reservation duration must be an integer."
        ) from exc

    if minutes <= 0:
        raise RuntimeError(
            "The inventory reservation duration must be greater than zero."
        )

    return minutes


def _get_reserved_quantities(
    db: Session,
    batch_ids: list[int],
    now: datetime,
) -> dict[int, int]:
    """Calculate unexpired active reservations for inventory batches."""

    if not batch_ids:
        return {}

    rows = db.execute(
        select(
            InventoryReservation.inventory_batch_id,
            func.sum(InventoryReservation.quantity),
        )
        .where(
            InventoryReservation.inventory_batch_id.in_(batch_ids),
            InventoryReservation.status == "active",
            InventoryReservation.expires_at > now,
        )
        .group_by(InventoryReservation.inventory_batch_id)
    ).all()

    return {
        batch_id: int(quantity)
        for batch_id, quantity in rows
    }


def get_available_stock(
    db: Session,
    product_id: int,
    now: datetime | None = None,
) -> int:
    """Return physical stock less all unexpired active reservations."""

    current_time = _get_utc_now(now)

    batches = db.scalars(
        select(InventoryBatch)
        .where(InventoryBatch.product_id == product_id)
        .order_by(
            InventoryBatch.received_at,
            InventoryBatch.id,
        )
    ).all()

    reserved = _get_reserved_quantities(
        db,
        [batch.id for batch in batches],
        current_time,
    )

    available = 0

    for batch in batches:
        reserved_quantity = reserved.get(batch.id, 0)

        if reserved_quantity > batch.quantity_remaining:
            raise RuntimeError(
                f"Reservations exceed physical stock for batch {batch.id}."
            )

        available += batch.quantity_remaining - reserved_quantity

    return available


def reserve_inventory_for_order_item(
    db: Session,
    order_item_id: int,
    now: datetime | None = None,
) -> list[InventoryReservation]:
    """
    Reserve FIFO inventory for an existing pending, unpaid order item.

    The caller owns the transaction. This function does not commit.
    """

    current_time = _get_utc_now(now)

    # Lock the parent order first.
    order = db.scalar(
        select(Order)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(OrderItem.id == order_item_id)
        .with_for_update(of=Order)
    )

    if order is None:
        raise ValueError(
            "The order associated with this item was not found."
        )

    if order.status != "pending":
        raise ValueError(
            "Only pending orders can reserve inventory."
        )

    if order.payment_status != "unpaid":
        raise ValueError(
            "Only unpaid orders can reserve inventory."
        )

    order_item = db.get(OrderItem, order_item_id)

    if order_item is None:
        raise ValueError("Order item not found.")

    if order_item.quantity <= 0:
        raise ValueError("Order quantity must be greater than zero.")

    # Make repeated calls safe without creating duplicate reservations.
    existing_reservations = db.scalars(
        select(InventoryReservation)
        .where(
            InventoryReservation.order_item_id == order_item_id
        )
        .order_by(InventoryReservation.id)
    ).all()

    if existing_reservations:
        if (
            all(
                reservation.status == "active"
                and reservation.expires_at > current_time
                for reservation in existing_reservations
            )
            and sum(
                reservation.quantity
                for reservation in existing_reservations
            ) == order_item.quantity
        ):
            return existing_reservations

        raise ValueError(
            "This order item already has reservation history."
        )

    # Lock the product to serialize stock-changing operations.
    product = db.scalar(
        select(Product)
        .where(
            Product.id == order_item.product_id,
            Product.is_active.is_(True),
        )
        .with_for_update()
    )

    if product is None:
        raise ValueError("The product is unavailable.")

    # Lock inventory batches in FIFO order.
    batches = db.scalars(
        select(InventoryBatch)
        .where(
            InventoryBatch.product_id == product.id,
            InventoryBatch.quantity_remaining > 0,
        )
        .order_by(
            InventoryBatch.received_at,
            InventoryBatch.id,
        )
        .with_for_update()
    ).all()

    reserved = _get_reserved_quantities(
        db,
        [batch.id for batch in batches],
        current_time,
    )

    available_by_batch = {}

    for batch in batches:
        reserved_quantity = reserved.get(batch.id, 0)

        if reserved_quantity > batch.quantity_remaining:
            raise RuntimeError(
                f"Reservations exceed physical stock for batch {batch.id}."
            )

        available_by_batch[batch.id] = (
            batch.quantity_remaining - reserved_quantity
        )

    total_available = sum(available_by_batch.values())

    if total_available < order_item.quantity:
        raise ValueError(
            f"Insufficient available stock for {product.name}. "
            f"Available: {total_available}, "
            f"requested: {order_item.quantity}."
        )

    reservation_minutes = get_reservation_duration_minutes(db)

    expires_at = current_time + timedelta(
        minutes=reservation_minutes
    )

    remaining = order_item.quantity
    reservations = []

    for batch in batches:
        if remaining == 0:
            break

        available = available_by_batch[batch.id]

        if available <= 0:
            continue

        reserved_quantity = min(available, remaining)

        reservation = InventoryReservation(
            order_item_id=order_item.id,
            inventory_batch_id=batch.id,
            quantity=reserved_quantity,
            unit_cost=batch.unit_cost,
            status="active",
            expires_at=expires_at,
        )

        db.add(reservation)
        reservations.append(reservation)

        remaining -= reserved_quantity

    if remaining != 0:
        raise RuntimeError(
            "Inventory reservation could not allocate the full quantity."
        )

    db.flush()

    return reservations


def _release_active_reservations(
    db: Session,
    order_id: int,
    now: datetime,
) -> int:
    """
    Release all active reservations for an order.

    Reservations whose deadlines have passed are marked expired.
    Other active reservations are marked released.

    Returns the number marked expired.
    """

    reservations = db.scalars(
        select(InventoryReservation)
        .join(
            OrderItem,
            OrderItem.id == InventoryReservation.order_item_id,
        )
        .where(
            OrderItem.order_id == order_id,
            InventoryReservation.status == "active",
        )
        .order_by(InventoryReservation.id)
        .with_for_update(of=InventoryReservation)
    ).all()

    expired_count = 0

    for reservation in reservations:
        if reservation.expires_at <= now:
            reservation.status = "expired"
            expired_count += 1
        else:
            reservation.status = "released"

        reservation.released_at = now

    db.flush()

    return expired_count


def release_order_reservations(
    db: Session,
    order_id: int,
    now: datetime | None = None,
) -> int:
    """
    Release active reservations for a pending, unpaid order.

    The caller owns the transaction.
    """

    current_time = _get_utc_now(now)

    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
    )

    if order is None:
        raise ValueError("Order not found.")

    if order.status != "pending":
        raise ValueError(
            "Only pending orders can release reservations."
        )

    if order.payment_status == "paid":
        raise ValueError(
            "Reservations for a paid order cannot be released this way."
        )

    return _release_active_reservations(
        db,
        order_id,
        current_time,
    )


def expire_due_reservations(
    db: Session,
    limit: int = 100,
    now: datetime | None = None,
) -> int:
    """
    Expire pending unpaid orders whose reservations have reached
    their deadlines.

    All active reservations belonging to an expired order are released.
    Orders already paid or otherwise no longer pending are not expired.

    The caller owns the transaction.
    """

    if limit <= 0:
        raise ValueError("Expiration batch limit must be positive.")

    current_time = _get_utc_now(now)

    candidate_order_ids = (
        select(OrderItem.order_id)
        .join(
            InventoryReservation,
            InventoryReservation.order_item_id == OrderItem.id,
        )
        .join(
            Order,
            Order.id == OrderItem.order_id,
        )
        .where(
            InventoryReservation.status == "active",
            InventoryReservation.expires_at <= current_time,
            Order.status == "pending",
            Order.payment_status.in_(
                ["unpaid", "pending", "failed"]
            ),
        )
        .distinct()
        .order_by(OrderItem.order_id)
        .limit(limit)
    )

    orders = db.scalars(
        select(Order)
        .where(
            Order.id.in_(candidate_order_ids),
            Order.status == "pending",
            Order.payment_status.in_(
                ["unpaid", "pending", "failed"]
            ),
        )
        .order_by(Order.id)
        .with_for_update(skip_locked=True)
    ).all()

    expired_count = 0

    for order in orders:
        # Recheck due reservations after obtaining the order lock.
        due_count = db.scalar(
            select(func.count(InventoryReservation.id))
            .join(
                OrderItem,
                OrderItem.id == InventoryReservation.order_item_id,
            )
            .where(
                OrderItem.order_id == order.id,
                InventoryReservation.status == "active",
                InventoryReservation.expires_at <= current_time,
            )
        ) or 0

        if due_count == 0:
            continue

        expired_count += _release_active_reservations(
            db,
            order.id,
            current_time,
        )

        order.status = "expired"

    db.flush()

    return expired_count
