
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation
from app.models.product import Product
from app.schemas.inventory import InventoryReceive
from app.services.audit_service import record_audit_event
from app.services.inventory_reservation_service import get_available_stock


def receive_inventory(
    db: Session,
    product_id: int,
    data: InventoryReceive,
    actor_user_id: int | None = None,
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
        db.flush()
        from app.models.inventory_movement import InventoryMovement
        db.add(InventoryMovement(
            product_id=product_id, inventory_batch_id=batch.id,
            actor_user_id=actor_user_id, movement_type="receipt",
            quantity_delta=data.quantity, unit_cost=data.unit_cost,
            reference=data.reference, note="Stock receipt",
        ))
        if actor_user_id is not None:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                action="inventory.stock_received",
                entity_type="inventory_batch",
                entity_id=batch.id,
                details={
                    "product_id": product_id,
                    "quantity_received": data.quantity,
                    "unit_cost": str(data.unit_cost),
                    "reference": data.reference,
                },
            )
        db.commit()
        db.refresh(batch)
        return batch
    except Exception:
        db.rollback()
        raise


def list_inventory_batches(
    db: Session,
    product_id: int,
    offset: int = 0,
    limit: int = 50,
) -> list[InventoryBatch]:
    statement = (
        select(InventoryBatch)
        .where(InventoryBatch.product_id == product_id)
        .order_by(InventoryBatch.received_at, InventoryBatch.id)
        .offset(offset)
        .limit(limit)
    )
    return db.scalars(statement).all()


def get_inventory_summary(
    db: Session,
    product_id: int,
) -> dict | None:
    product = db.get(Product, product_id)

    if product is None:
        return None

    totals = db.execute(
        select(
            func.coalesce(func.sum(InventoryBatch.quantity_received), 0),
            func.coalesce(func.sum(InventoryBatch.quantity_remaining), 0),
        ).where(InventoryBatch.product_id == product_id)
    ).one()
    total_received = int(totals[0] or 0)
    quantity_remaining = int(totals[1] or 0)
    quantity_deducted = total_received - quantity_remaining
    quantity_available = get_available_stock(db, product_id)
    quantity_reserved = quantity_remaining - quantity_available

    return {
        "product_id": product.id,
        "product_name": product.name,
        "sku": product.sku,
        "total_quantity_received": total_received,
        "quantity_remaining": quantity_remaining,
        "quantity_reserved": quantity_reserved,
        "quantity_available": quantity_available,
        "quantity_deducted": quantity_deducted,
        "low_stock_threshold": product.low_stock_threshold,
        "is_low_stock": quantity_available <= product.low_stock_threshold,
    }


def adjust_inventory_fifo(
    db: Session,
    product_id: int,
    quantity: int,
    reason: str,
    actor_user_id: int,
) -> dict | None:
    """Write off stock FIFO without creating revenue or a fake sales record."""
    from app.models.inventory_movement import InventoryMovement

    if quantity <= 0:
        raise ValueError("Adjustment quantity must be greater than zero.")
    if len(reason.strip()) < 10:
        raise ValueError("A stock adjustment reason of at least 10 characters is required.")
    adjustment_reference = f"ADJ-{uuid4().hex[:12].upper()}"
    product = db.scalar(select(Product).where(Product.id == product_id).with_for_update())
    if product is None:
        return None
    batches = db.scalars(
        select(InventoryBatch).where(
            InventoryBatch.product_id == product_id,
            InventoryBatch.quantity_remaining > 0,
        ).order_by(InventoryBatch.received_at, InventoryBatch.id).with_for_update()
    ).all()
    now = datetime.now(UTC)
    batch_ids = [batch.id for batch in batches]
    reserved_rows = db.execute(
        select(InventoryReservation.inventory_batch_id, func.coalesce(func.sum(InventoryReservation.quantity), 0))
        .where(InventoryReservation.inventory_batch_id.in_(batch_ids), InventoryReservation.status == "active", InventoryReservation.expires_at > now)
        .group_by(InventoryReservation.inventory_batch_id)
    ).all() if batch_ids else []
    reserved = {batch_id: int(amount) for batch_id, amount in reserved_rows}
    available = {batch.id: batch.quantity_remaining - reserved.get(batch.id, 0) for batch in batches}
    if any(value < 0 for value in available.values()):
        raise RuntimeError("Active reservations exceed physical stock.")
    total_available = sum(available.values())
    if total_available < quantity:
        raise ValueError(f"Insufficient unreserved stock. Available: {total_available}.")

    remaining = quantity
    for batch in batches:
        if remaining <= 0:
            break
        take = min(available[batch.id], remaining)
        if take <= 0:
            continue
        batch.quantity_remaining -= take
        db.add(InventoryMovement(
            product_id=product_id,
            inventory_batch_id=batch.id,
            actor_user_id=actor_user_id,
            movement_type="adjustment",
            quantity_delta=-take,
            unit_cost=batch.unit_cost,
            reference=adjustment_reference,
            note=reason.strip(),
        ))
        remaining -= take
    record_audit_event(db, actor_user_id=actor_user_id, action="inventory.stock_adjusted", entity_type="product", entity_id=product_id, details={"quantity": quantity, "reason": reason.strip()})
    db.commit()
    return {"product_id": product_id, "quantity_adjusted": quantity, "reason": reason.strip()}


def list_inventory_movements(db: Session, product_id: int, offset: int = 0, limit: int = 50):
    from app.models.inventory_movement import InventoryMovement
    return db.scalars(
        select(InventoryMovement).where(InventoryMovement.product_id == product_id)
        .order_by(InventoryMovement.created_at.desc(), InventoryMovement.id.desc())
        .offset(offset).limit(limit)
    ).all()
