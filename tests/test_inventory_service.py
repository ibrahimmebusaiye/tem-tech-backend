
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.database.session import engine
from app.models.product import Product
from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation
from app.models.order import Order, OrderItem
from app.models.user import User
from app.services.inventory_service import deduct_inventory_fifo


@pytest.fixture
def db():
    connection = engine.connect()
    transaction = connection.begin()

    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
    )

    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def product_with_inventory(db):
    product = Product(
        sku="TEST-INV-001",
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


def test_customer_sale_uses_customer_price(db, product_with_inventory):
    result = deduct_inventory_fifo(
        db,
        product_with_inventory.id,
        quantity=2,
        sale_type="customer",
    )

    assert result["selling_price"] == Decimal("100.00")
    assert result["revenue"] == Decimal("200.00")
    assert result["cost_of_goods_sold"] == Decimal("100.00")
    assert result["gross_profit"] == Decimal("100.00")


def test_engineer_sale_uses_engineer_price(db, product_with_inventory):
    result = deduct_inventory_fifo(
        db,
        product_with_inventory.id,
        quantity=2,
        sale_type="engineer",
    )

    assert result["selling_price"] == Decimal("80.00")
    assert result["revenue"] == Decimal("160.00")
    assert result["cost_of_goods_sold"] == Decimal("100.00")
    assert result["gross_profit"] == Decimal("60.00")


def test_deduction_rejects_insufficient_stock(
    db,
    product_with_inventory,
):
    with pytest.raises(ValueError, match="Insufficient stock"):
        deduct_inventory_fifo(
            db,
            product_with_inventory.id,
            quantity=11,
            sale_type="customer",
        )


def test_deduction_rejects_invalid_sale_type(
    db,
    product_with_inventory,
):
    with pytest.raises(ValueError, match="Sale type"):
        deduct_inventory_fifo(
            db,
            product_with_inventory.id,
            quantity=1,
            sale_type="wholesale",
        )


def test_direct_sale_cannot_consume_reserved_inventory(
    db,
    product_with_inventory,
):
    unique_id = uuid.uuid4().hex

    customer = User(
        email=f"reserved-stock-{unique_id}@example.com",
        password_hash="test-password-hash",
        first_name="Reserved",
        last_name="Stock Customer",
        is_active=True,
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

    batch = db.query(InventoryBatch).filter_by(
        product_id=product_with_inventory.id
    ).one()

    reservation = InventoryReservation(
        order_item_id=order_item.id,
        inventory_batch_id=batch.id,
        quantity=7,
        unit_cost=Decimal("50.00"),
        status="active",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
    )
    db.add(reservation)
    db.flush()

    # Physical stock is 10, but only 3 units are available.
    with pytest.raises(
        ValueError,
        match="Insufficient stock after active reservations",
    ):
        deduct_inventory_fifo(
            db,
            product_with_inventory.id,
            quantity=4,
            sale_type="customer",
        )

    db.refresh(batch)

    assert batch.quantity_remaining == 10
