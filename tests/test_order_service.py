
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.core.roles import ENGINEER
from app.models.delivery import DeliveryQuote, DispatchLocation
from app.models.engineer_application import EngineerApplication
from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.role import Role, UserRole
from app.models.user import User
from app.services.order_service import (
    cancel_order,
    create_order,
    get_order,
    list_all_orders,
    list_customer_orders,
)


@pytest.fixture
def db():
    from app.database.session import engine as app_engine

    connection = app_engine.connect()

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
        email=f"order-customer-{unique_id}@example.com",
        password_hash="test-password-hash",
        first_name="Order",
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
        name="Test Order Product",
        sku=f"ORDER-{unique_id}",
        category="Accessories",
        price=100,
        engineer_price=80,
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
        unit_cost=50,
    )
    db.add(batch)
    db.flush()

    return batch


def create_test_delivery_quote(
    db,
    customer,
    fee=Decimal("500.00"),
):
    """Create a valid delivery quote for order service tests."""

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

    now = datetime.now(UTC)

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

        delivery_fee=fee,
        currency="NGN",

        quoted_at=now,
        expires_at=now + timedelta(minutes=30),
    )

    db.add(quote)
    db.flush()

    return quote


def assign_engineer_role(db, user):
    """Assign the approved ENGINEER role to a user."""

    role = db.query(Role).filter(
        Role.name == ENGINEER
    ).one_or_none()

    if role is None:
        role = Role(
            name=ENGINEER,
            description="Approved phone repair engineer",
        )
        db.add(role)
        db.flush()

    user_role = UserRole(
        user_id=user.id,
        role_id=role.id,
    )
    db.add(user_role)
    db.flush()

    return user_role


def test_create_order_reserves_stock_and_calculates_totals(
    db,
    customer,
    product,
    inventory_batch,
):
    quote = create_test_delivery_quote(db, customer)

    order = create_order(
        db,
        customer.id,
        {
            "delivery_quote_id": quote.id,
            "items": [
                {
                    "product_id": product.id,
                    "quantity": 2,
                }
            ],
        },
    )

    assert order.customer_id == customer.id
    assert order.status == "pending"
    assert order.payment_status == "unpaid"

    # Product financial calculations remain separate.
    assert order.revenue == Decimal("200.00")
    assert order.cost_of_goods_sold == Decimal("100.00")
    assert order.gross_profit == Decimal("100.00")

    # Delivery fee is included in the amount payable.
    assert order.total_amount == Decimal("700.00")

    assert order.items[0].unit_price == Decimal("100.00")

    # Delivery snapshot is attached to the order.
    assert order.delivery is not None
    assert order.delivery.delivery_fee == Decimal("500.00")
    assert order.delivery.delivery_method == "home_delivery"
    assert order.delivery.recipient_name == "Test Customer"

    # Quote has been consumed.
    db.refresh(quote)
    assert quote.status == "used"

    db.refresh(inventory_batch)

    # Physical stock is unchanged.
    assert inventory_batch.quantity_remaining == 10

    reservations = db.query(InventoryReservation).join(
        OrderItem,
        OrderItem.id == InventoryReservation.order_item_id,
    ).filter(
        OrderItem.order_id == order.id,
    ).all()

    assert sum(item.quantity for item in reservations) == 2
    assert all(item.status == "active" for item in reservations)

    # No final batch allocations before payment verification.
    assert order.items[0].batch_allocations == []


def test_approved_engineer_receives_engineer_price(
    db,
    customer,
    product,
    inventory_batch,
):
    assign_engineer_role(db, customer)

    approved_application = EngineerApplication(
        user_id=customer.id,
        full_name="Order Customer",
        email=customer.email,
        phone="+2348000000000",
        business_name="Approved Repair Business",
        business_location="Ilorin, Kwara State",
        repair_experience="Five years of phone repair experience",
        selfie_path="private_uploads/test-selfie.jpg",
        status="approved",
    )

    db.add(approved_application)
    db.flush()

    quote = create_test_delivery_quote(db, customer)

    order = create_order(
        db,
        customer.id,
        {
            "delivery_quote_id": quote.id,
            "items": [
                {
                    "product_id": product.id,
                    "quantity": 2,
                }
            ],
        },
    )

    assert order.customer_id == customer.id
    assert order.items[0].unit_price == Decimal("80.00")

    assert order.revenue == Decimal("160.00")
    assert order.cost_of_goods_sold == Decimal("100.00")
    assert order.gross_profit == Decimal("60.00")

    assert order.total_amount == Decimal("660.00")

    db.refresh(inventory_batch)
    assert inventory_batch.quantity_remaining == 10


def test_pending_engineer_applicant_receives_regular_price(
    db,
    product,
    inventory_batch,
):
    unique_id = uuid.uuid4().hex

    applicant = User(
        email=f"pending-engineer-{unique_id}@example.com",
        password_hash="test-password-hash",
        first_name="Pending",
        last_name="Engineer",
        is_active=True,
    )
    db.add(applicant)
    db.flush()

    application = EngineerApplication(
        user_id=applicant.id,
        full_name="Pending Engineer",
        email=applicant.email,
        phone="+2348000000000",
        business_name="Pending Repair Business",
        business_location="Ilorin, Kwara State",
        repair_experience="Three years of phone repair experience",
        selfie_path="private_uploads/test-selfie.jpg",
        status="pending",
    )
    db.add(application)
    db.flush()

    engineer_role = db.query(Role).join(
        UserRole,
        UserRole.role_id == Role.id,
    ).filter(
        UserRole.user_id == applicant.id,
        Role.name == ENGINEER,
    ).first()

    assert engineer_role is None

    quote = create_test_delivery_quote(db, applicant)

    order = create_order(
        db,
        applicant.id,
        {
            "delivery_quote_id": quote.id,
            "items": [
                {
                    "product_id": product.id,
                    "quantity": 2,
                }
            ],
        },
    )

    assert order.items[0].unit_price == Decimal("100.00")
    assert order.revenue == Decimal("200.00")
    assert order.cost_of_goods_sold == Decimal("100.00")
    assert order.gross_profit == Decimal("100.00")

    assert order.total_amount == Decimal("700.00")

    assert order.status == "pending"
    assert order.payment_status == "unpaid"



def test_create_order_rejects_insufficient_available_stock(
    db,
    customer,
    product,
    inventory_batch,
):
    quote = create_test_delivery_quote(db, customer)

    with pytest.raises(
        ValueError,
        match="Insufficient available stock",
    ):
        create_order(
            db,
            customer.id,
            {
                "delivery_quote_id": quote.id,
                "items": [
                    {
                        "product_id": product.id,
                        "quantity": 11,
                    }
                ],
            },
        )

    db.refresh(inventory_batch)

    assert inventory_batch.quantity_remaining == 10

    assert (
        db.query(Order)
        .filter(Order.customer_id == customer.id)
        .count()
        == 0
    )

    # Failed order creation must not leave inventory reservations.
    assert db.query(InventoryReservation).count() == 0

    # Failed order creation must not consume the quote.
    db.refresh(quote)
    assert quote.status == "quoted"



def test_cancel_order_releases_reservation_without_deducting_stock(
    db,
    customer,
    product,
    inventory_batch,
):
    quote = create_test_delivery_quote(db, customer)

    order = create_order(
        db,
        customer.id,
        {
            "delivery_quote_id": quote.id,
            "items": [
                {
                    "product_id": product.id,
                    "quantity": 3,
                }
            ],
        },
    )

    cancel_order(db, order.id, customer.id)

    db.refresh(inventory_batch)
    assert inventory_batch.quantity_remaining == 10

    refreshed_order = get_order(db, order.id)
    assert refreshed_order.status == "cancelled"

    reservations = db.query(InventoryReservation).join(
        OrderItem,
        OrderItem.id == InventoryReservation.order_item_id,
    ).filter(
        OrderItem.order_id == order.id,
    ).all()

    assert len(reservations) == 1
    assert reservations[0].status == "released"


def test_customer_cannot_cancel_another_customers_order(
    db,
    customer,
    product,
    inventory_batch,
):
    quote = create_test_delivery_quote(db, customer)

    order = create_order(
        db,
        customer.id,
        {
            "delivery_quote_id": quote.id,
            "items": [
                {
                    "product_id": product.id,
                    "quantity": 2,
                }
            ],
        },
    )

    unique_id = uuid.uuid4().hex

    another_customer = User(
        email=f"another-order-customer-{unique_id}@example.com",
        password_hash="test-password-hash",
        first_name="Another",
        last_name="Customer",
        is_active=True,
    )
    db.add(another_customer)
    db.flush()

    with pytest.raises(PermissionError):
        cancel_order(db, order.id, another_customer.id)

    db.refresh(inventory_batch)

    # The reservation remains active and physical stock is unchanged.
    assert inventory_batch.quantity_remaining == 10

    reservation = db.query(InventoryReservation).join(
        OrderItem,
        OrderItem.id == InventoryReservation.order_item_id,
    ).filter(
        OrderItem.order_id == order.id,
    ).one()

    assert reservation.status == "active"


def test_order_queries_return_expected_orders(
    db,
    customer,
    product,
    inventory_batch,
):
    quote = create_test_delivery_quote(db, customer)

    order = create_order(
        db,
        customer.id,
        {
            "delivery_quote_id": quote.id,
            "items": [
                {
                    "product_id": product.id,
                    "quantity": 1,
                }
            ],
        },
    )

    assert get_order(db, order.id).id == order.id

    # Delivery snapshot is also returned by order queries.
    assert get_order(db, order.id).delivery is not None

    customer_orders = list_customer_orders(db, customer.id)

    assert any(
        existing.id == order.id
        for existing in customer_orders
    )

    all_orders = list_all_orders(db)

    assert any(
        existing.id == order.id
        for existing in all_orders
    )


def test_customer_cannot_use_another_customers_delivery_quote(
    db,
    customer,
    product,
    inventory_batch,
):
    other_customer = User(
        email=f"other-quote-{uuid.uuid4().hex}@example.com",
        password_hash="test-password-hash",
        first_name="Other",
        last_name="Customer",
        is_active=True,
    )
    db.add(other_customer)
    db.flush()

    quote = create_test_delivery_quote(db, other_customer)

    with pytest.raises(ValueError, match="Delivery quote not found"):
        create_order(
            db,
            customer.id,
            {
                "delivery_quote_id": quote.id,
                "items": [
                    {
                        "product_id": product.id,
                        "quantity": 1,
                    }
                ],
            },
        )

    db.refresh(quote)

    assert quote.status == "quoted"
    assert db.query(Order).filter(
        Order.customer_id == customer.id
    ).count() == 0

    assert db.query(InventoryReservation).count() == 0


def test_delivery_quote_cannot_be_reused(
    db,
    customer,
    product,
    inventory_batch,
):
    quote = create_test_delivery_quote(db, customer)

    payload = {
        "delivery_quote_id": quote.id,
        "items": [
            {
                "product_id": product.id,
                "quantity": 2,
            }
        ],
    }

    first_order = create_order(
        db,
        customer.id,
        payload,
    )

    assert first_order.delivery is not None

    db.refresh(quote)
    assert quote.status == "used"

    with pytest.raises(
        ValueError,
        match="not available for checkout",
    ):
        create_order(
            db,
            customer.id,
            payload,
        )

    assert db.query(Order).filter(
        Order.customer_id == customer.id
    ).count() == 1

    assert db.query(InventoryReservation).join(
        OrderItem,
        OrderItem.id == InventoryReservation.order_item_id,
    ).filter(
        OrderItem.order_id == first_order.id,
    ).count() == 1


def test_expired_delivery_quote_cannot_create_order(
    db,
    customer,
    product,
    inventory_batch,
):
    quote = create_test_delivery_quote(db, customer)

    quote.expires_at = (
        datetime.now(UTC) - timedelta(minutes=5)
    )
    db.flush()

    with pytest.raises(
        ValueError,
        match="delivery quote has expired",
    ):
        create_order(
            db,
            customer.id,
            {
                "delivery_quote_id": quote.id,
                "items": [
                    {
                        "product_id": product.id,
                        "quantity": 1,
                    }
                ],
            },
        )

    db.refresh(quote)

    # Failed checkout must not consume the quote.
    assert quote.status == "quoted"

    assert db.query(Order).filter(
        Order.customer_id == customer.id
    ).count() == 0

    assert db.query(InventoryReservation).count() == 0
