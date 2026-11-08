
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import engine
from app.models.delivery import DispatchLocation, DeliveryQuote
from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.user import User
from app.services.order_service import create_order
from app.services.inventory_reservation_service import (
    expire_due_reservations,
    reserve_inventory_for_order_item,
)


@pytest.fixture
def db():
    connection = engine.connect()
    connection.exec_driver_sql("BEGIN")
    outer_transaction = connection.get_transaction()

    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
    )

    yield session

    session.close()

    if outer_transaction is not None and outer_transaction.is_active:
        outer_transaction.rollback()

    connection.close()


@pytest.fixture
def customer(db):
    unique_id = uuid.uuid4().hex

    user = User(
        email=f"reservation-{unique_id}@example.com",
        password_hash="test-password-hash",
        first_name="Reservation",
        last_name="Customer",
        is_active=True,
    )

    db.add(user)
    db.flush()

    return user


@pytest.fixture
def product(db):
    unique_id = uuid.uuid4().hex[:12]

    item = Product(
        name="Reservation Test Product",
        sku=f"RES-{unique_id}",
        category="Accessories",
        price=Decimal("100.00"),
        engineer_price=Decimal("80.00"),
        is_active=True,
    )

    db.add(item)
    db.flush()

    return item


@pytest.fixture
def inventory_batch(db, product):
    batch = InventoryBatch(
        product_id=product.id,
        quantity_received=10,
        quantity_remaining=10,
        unit_cost=Decimal("50.00"),
    )

    db.add(batch)
    db.flush()

    return batch


def create_test_delivery_quote(db, customer):
    unique_id = uuid.uuid4().hex[:12]

    location = DispatchLocation(
        code=f"TEST-{unique_id}",
        name="Test Dispatch Branch",
        address_line="Challenge Bookshop Complex",
        city="Ilorin",
        state="Kwara",
        country="Nigeria",
        is_default=False,
        is_active=True,
    )

    db.add(location)
    db.flush()

    now = datetime.now(timezone.utc)

    quote = DeliveryQuote(
        quote_number=f"TQ-{uuid.uuid4().hex[:12].upper()}",
        customer_id=customer.id,
        dispatch_location_id=location.id,
        dispatch_location_name=location.name,
        dispatch_address_line=location.address_line,
        dispatch_city=location.city,
        dispatch_state=location.state,
        delivery_method="home_delivery",
        pricing_method="fixed_rate",
        status="quoted",
        recipient_name="Test Customer",
        recipient_phone="+2348000000000",
        address_line="Test Street",
        area="Challenge",
        city="Ilorin",
        lga="Ilorin West",
        state="Kwara",
        country="Nigeria",
        delivery_fee=Decimal("500.00"),
        currency="NGN",
        quoted_at=now,
        expires_at=now + timedelta(minutes=30),
    )

    db.add(quote)
    db.flush()

    return quote


def create_test_order(db, customer, product, quantity=2):
    quote = create_test_delivery_quote(db, customer)

    return create_order(
        db,
        customer.id,
        {
            "items": [
                {
                    "product_id": product.id,
                    "quantity": quantity,
                }
            ],
            "delivery_quote_id": quote.id,
        },
    )


def get_order_reservations(db, order_id):
    return db.scalars(
        select(InventoryReservation)
        .join(
            OrderItem,
            OrderItem.id == InventoryReservation.order_item_id,
        )
        .where(OrderItem.order_id == order_id)
        .order_by(InventoryReservation.id)
    ).all()


def test_reservation_uses_fifo_across_inventory_batches(
    db,
    customer,
    product,
):
    now = datetime.now(timezone.utc)

    first_batch = InventoryBatch(
        product_id=product.id,
        quantity_received=2,
        quantity_remaining=2,
        unit_cost=Decimal("40.00"),
        received_at=now - timedelta(days=2),
    )

    second_batch = InventoryBatch(
        product_id=product.id,
        quantity_received=5,
        quantity_remaining=5,
        unit_cost=Decimal("50.00"),
        received_at=now - timedelta(days=1),
    )

    db.add_all([first_batch, second_batch])
    db.flush()

    order = create_test_order(
        db,
        customer,
        product,
        quantity=4,
    )

    reservations = get_order_reservations(db, order.id)

    assert len(reservations) == 2

    assert reservations[0].inventory_batch_id == first_batch.id
    assert reservations[0].quantity == 2
    assert reservations[0].unit_cost == Decimal("40.00")

    assert reservations[1].inventory_batch_id == second_batch.id
    assert reservations[1].quantity == 2
    assert reservations[1].unit_cost == Decimal("50.00")

    db.refresh(first_batch)
    db.refresh(second_batch)

    # Reservations must not physically deduct stock.
    assert first_batch.quantity_remaining == 2
    assert second_batch.quantity_remaining == 5


def test_reservation_creation_is_idempotent(
    db,
    customer,
    product,
    inventory_batch,
):
    order = create_test_order(
        db,
        customer,
        product,
        quantity=3,
    )

    order_item = order.items[0]

    first_result = get_order_reservations(db, order.id)

    second_result = reserve_inventory_for_order_item(
        db,
        order_item.id,
    )

    assert len(first_result) == 1
    assert len(second_result) == 1

    assert second_result[0].id == first_result[0].id

    assert (
        db.query(InventoryReservation)
        .filter(
            InventoryReservation.order_item_id == order_item.id
        )
        .count()
        == 1
    )


def test_expired_reservation_expires_unpaid_order(
    db,
    customer,
    product,
    inventory_batch,
):
    order = create_test_order(
        db,
        customer,
        product,
        quantity=2,
    )

    reservation = get_order_reservations(db, order.id)[0]

    now = datetime.now(timezone.utc)

    reservation.expires_at = now - timedelta(minutes=1)
    db.flush()

    expired_count = expire_due_reservations(
        db,
        now=now,
    )

    db.refresh(order)
    db.refresh(reservation)
    db.refresh(inventory_batch)

    assert expired_count == 1
    assert order.status == "expired"
    assert order.payment_status == "unpaid"
    assert reservation.status == "expired"
    assert reservation.released_at is not None

    # Expiration releases stock; it does not deduct physical inventory.
    assert inventory_batch.quantity_remaining == 10


def test_paid_order_is_not_expired(
    db,
    customer,
    product,
    inventory_batch,
):
    order = create_test_order(
        db,
        customer,
        product,
        quantity=2,
    )

    reservation = get_order_reservations(db, order.id)[0]

    now = datetime.now(timezone.utc)

    # Simulate payment verification winning a race with expiry.
    order.payment_status = "paid"
    reservation.expires_at = now - timedelta(minutes=1)

    db.flush()

    expired_count = expire_due_reservations(
        db,
        now=now,
    )

    db.refresh(order)
    db.refresh(reservation)

    assert expired_count == 0
    assert order.status == "pending"
    assert order.payment_status == "paid"
    assert reservation.status == "active"


def test_non_pending_order_cannot_create_new_reservations(
    db,
    customer,
    product,
    inventory_batch,
):
    order = create_test_order(
        db,
        customer,
        product,
        quantity=2,
    )

    order.status = "confirmed"
    db.flush()

    with pytest.raises(
        ValueError,
        match="Only pending orders can reserve inventory",
    ):
        reserve_inventory_for_order_item(
            db,
            order.items[0].id,
        )
