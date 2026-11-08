
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation
from app.models.product import Product
from app.schemas.inventory import InventoryReceive


def receive_inventory(
    db: Session,
    product_id: int,
    data: InventoryReceive,
) -> InventoryBatch | None:
    product = db.scalar(
        select(Product)
        .where(Product.id == product_id)
        .with_for_update()
    )

    if product is None:
        return None

    batch = InventoryBatch(
        product_id=product_id,
        quantity_received=data.quantity,
        quantity_remaining=data.quantity,
        unit_cost=data.unit_cost,
        supplier=data.supplier,
        reference=data.reference,
    )

    try:
        db.add(batch)
        db.commit()
        db.refresh(batch)
        return batch
    except Exception:
        db.rollback()
        raise


def list_inventory_batches(
    db: Session,
    product_id: int,
) -> list[InventoryBatch]:
    statement = (
        select(InventoryBatch)
        .where(InventoryBatch.product_id == product_id)
        .order_by(InventoryBatch.received_at, InventoryBatch.id)
    )
    return db.scalars(statement).all()


def deduct_inventory_fifo(
    db: Session,
    product_id: int,
    quantity: int,
    sale_type: str = "customer",
) -> dict | None:
    """
    Deduct inventory using FIFO while protecting active online reservations.

    The product lock serializes this operation with online reservations.
    """

    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")

    product = db.scalar(
        select(Product)
        .where(Product.id == product_id)
        .with_for_update()
    )

    if product is None:
        return None

    if sale_type not in {"customer", "engineer"}:
        raise ValueError("Sale type must be 'customer' or 'engineer'.")

    batches = db.scalars(
        select(InventoryBatch)
        .where(
            InventoryBatch.product_id == product_id,
            InventoryBatch.quantity_remaining > 0,
        )
        .order_by(
            InventoryBatch.received_at,
            InventoryBatch.id,
        )
        .with_for_update()
    ).all()

    batch_ids = [batch.id for batch in batches]
    now = datetime.now(timezone.utc)

    reserved_rows = []

    if batch_ids:
        reserved_rows = db.execute(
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

    reserved_by_batch = {
        batch_id: int(reserved_quantity)
        for batch_id, reserved_quantity in reserved_rows
    }

    available_by_batch = {}

    for batch in batches:
        reserved_quantity = reserved_by_batch.get(batch.id, 0)

        if reserved_quantity > batch.quantity_remaining:
            raise RuntimeError(
                f"Reservations exceed physical stock for batch {batch.id}."
            )

        available_by_batch[batch.id] = (
            batch.quantity_remaining - reserved_quantity
        )

    available = sum(available_by_batch.values())

    if available < quantity:
        raise ValueError(
            f"Insufficient stock after active reservations. "
            f"Available: {available}, requested: {quantity}."
        )

    remaining_to_deduct = quantity
    total_cost = Decimal("0.00")

    for batch in batches:
        if remaining_to_deduct == 0:
            break

        batch_available = available_by_batch[batch.id]

        if batch_available <= 0:
            continue

        deducted = min(batch_available, remaining_to_deduct)

        batch.quantity_remaining -= deducted
        total_cost += batch.unit_cost * deducted
        remaining_to_deduct -= deducted

    selling_price = (
        product.engineer_price
        if sale_type == "engineer"
        else product.price
    )

    revenue = selling_price * quantity
    gross_profit = revenue - total_cost

    try:
        db.commit()

        return {
            "product_id": product_id,
            "quantity_sold": quantity,
            "cost_of_goods_sold": total_cost,
            "selling_price": selling_price,
            "revenue": revenue,
            "gross_profit": gross_profit,
        }
    except Exception:
        db.rollback()
        raise


def get_inventory_summary(
    db: Session,
    product_id: int,
) -> dict | None:
    product = db.get(Product, product_id)

    if product is None:
        return None

    batches = list_inventory_batches(db, product_id)

    total_received = sum(
        batch.quantity_received for batch in batches
    )

    quantity_remaining = sum(
        batch.quantity_remaining for batch in batches
    )

    quantity_sold = total_received - quantity_remaining

    return {
        "product_id": product.id,
        "product_name": product.name,
        "sku": product.sku,
        "total_quantity_received": total_received,
        "quantity_remaining": quantity_remaining,
        "quantity_sold": quantity_sold,
    }
