import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.database.session import engine
from app.models.inventory_batch import InventoryBatch
from app.models.inventory_movement import InventoryMovement
from app.models.inventory_reservation import InventoryReservation
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.user import User
from app.services.inventory_service import adjust_inventory_fifo


@pytest.fixture
def db():
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def actor(db):
    unique_id = uuid.uuid4().hex
    user = User(
        email=f"inventory-actor-{unique_id}@example.com",
        password_hash="test-password-hash",
        first_name="Inventory",
        last_name="Manager",
        is_active=True,
        is_email_verified=True,
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def product_with_inventory(db):
    product = Product(
        sku=f"TEST-INV-{uuid.uuid4().hex[:8]}",
        name="Test Product",
        category="Test",
        price=Decimal("100.00"),
        engineer_price=Decimal("80.00"),
        is_active=True,
    )
    db.add(product)
    db.flush()
    batch = InventoryBatch(
        product_id=product.id,
        quantity_received=10,
        quantity_remaining=10,
        unit_cost=Decimal("50.00"),
    )
    db.add(batch)
    db.flush()
    return product


def test_manual_adjustment_records_writeoff_without_creating_revenue(db, actor, product_with_inventory):
    result = adjust_inventory_fifo(db, product_with_inventory.id, quantity=2, reason="Damaged during inspection", actor_user_id=actor.id)
    batch = db.query(InventoryBatch).filter_by(product_id=product_with_inventory.id).one()
    movement = db.query(InventoryMovement).filter_by(product_id=product_with_inventory.id).one()
    assert result["quantity_adjusted"] == 2
    assert batch.quantity_remaining == 8
    assert movement.movement_type == "adjustment"
    assert movement.quantity_delta == -2
    assert movement.note == "Damaged during inspection"
    assert movement.order_id is None


def test_adjustment_rejects_insufficient_unreserved_stock(db, actor, product_with_inventory):
    with pytest.raises(ValueError, match="Insufficient unreserved stock"):
        adjust_inventory_fifo(db, product_with_inventory.id, quantity=11, reason="Damaged during inspection", actor_user_id=actor.id)


def test_adjustment_requires_a_reason(db, actor, product_with_inventory):
    with pytest.raises(ValueError, match="reason"):
        adjust_inventory_fifo(db, product_with_inventory.id, quantity=1, reason="bad", actor_user_id=actor.id)


def test_adjustment_cannot_consume_reserved_inventory(db, actor, product_with_inventory):
    unique_id = uuid.uuid4().hex
    customer = User(
        email=f"reserved-stock-{unique_id}@example.com",
        password_hash="test-password-hash",
        first_name="Reserved",
        last_name="Stock Customer",
        is_active=True,
        is_email_verified=True,
    )
    db.add(customer)
    db.flush()
    order = Order(
        order_number=f"TEM-{unique_id[:12].upper()}",
        customer_id=customer.id,
        status="pending",
        payment_status="unpaid",
        revenue=Decimal("700.00"),
        total_amount=Decimal("700.00"),
        cost_of_goods_sold=Decimal("350.00"),
        gross_profit=Decimal("350.00"),
    )
    db.add(order)
    db.flush()
    order_item = OrderItem(
        order_id=order.id,
        product_id=product_with_inventory.id,
        product_name=product_with_inventory.name,
        sku=product_with_inventory.sku,
        quantity=7,
        unit_price=Decimal("100.00"),
        revenue=Decimal("700.00"),
        cost_of_goods_sold=Decimal("0.00"),
        gross_profit=Decimal("0.00"),
    )
    db.add(order_item)
    db.flush()
    batch = db.query(InventoryBatch).filter_by(product_id=product_with_inventory.id).one()
    db.add(InventoryReservation(
        order_item_id=order_item.id,
        inventory_batch_id=batch.id,
        quantity=7,
        unit_cost=Decimal("50.00"),
        status="active",
        expires_at=datetime.now(UTC) + timedelta(minutes=15),
    ))
    db.flush()
    with pytest.raises(ValueError, match="Insufficient unreserved stock"):
        adjust_inventory_fifo(db, product_with_inventory.id, quantity=4, reason="Damaged during inspection", actor_user_id=actor.id)
    db.refresh(batch)
    assert batch.quantity_remaining == 10
