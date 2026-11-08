
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.dependencies.auth import get_current_user
from app.api.routes.reports import router as reports_router
from app.core.roles import CUSTOMER, STAFF, MANAGER
from app.database.session import engine, get_db
from app.models.delivery import DispatchLocation, OrderDelivery
from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.role import Role, UserRole
from app.models.user import User


# ---------------------------------------------------------
# DATABASE FIXTURE
# ---------------------------------------------------------

def _create_db_session():
    from sqlalchemy.orm import Session

    connection = engine.connect()
    transaction = connection.begin()

    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
    )

    return connection, transaction, session


import pytest


@pytest.fixture
def db():
    connection, transaction, session = _create_db_session()

    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


# ---------------------------------------------------------
# TEST HELPERS
# ---------------------------------------------------------

def create_test_user(db, email, role_name):
    role = db.scalar(
        select(Role).where(Role.name == role_name)
    )
    assert role is not None

    user = User(
        first_name="Report",
        last_name="Test",
        email=email,
        password_hash="test-password-hash",
        phone="08012345678",
        is_active=True,
        is_email_verified=True,
    )

    db.add(user)
    db.flush()

    db.add(
        UserRole(
            user_id=user.id,
            role_id=role.id,
        )
    )
    db.flush()

    return user


@pytest.fixture
def make_client(db):
    def create_client(user):
        app = FastAPI()
        app.include_router(reports_router)

        def override_current_user():
            return user

        def override_db():
            yield db

        app.dependency_overrides[get_current_user] = (
            override_current_user
        )
        app.dependency_overrides[get_db] = override_db

        return TestClient(app)

    return create_client


def create_test_product(db, sku="REPORT-TEST-001"):
    product = Product(
        sku=sku,
        name="Reporting Test Product",
        category="Accessories",
        price=Decimal("1500.00"),
        engineer_price=Decimal("1200.00"),
        is_active=True,
    )

    db.add(product)
    db.flush()

    return product


def create_test_order(
    db,
    customer,
    order_number,
    payment_status="unpaid",
    revenue=Decimal("1000.00"),
    total_amount=Decimal("1200.00"),
    created_at=None,
):
    order = Order(
        order_number=order_number,
        customer_id=customer.id,
        status="pending",
        payment_status=payment_status,
        revenue=revenue,
        total_amount=total_amount,
        cost_of_goods_sold=Decimal("600.00"),
        gross_profit=Decimal("400.00"),
    )

    if created_at is not None:
        order.created_at = created_at

    db.add(order)
    db.flush()

    return order


def create_test_order_item(db, order, product, quantity=1):
    item = OrderItem(
        order_id=order.id,
        product_id=product.id,
        product_name=product.name,
        sku=product.sku,
        quantity=quantity,
        unit_price=Decimal("1000.00"),
        revenue=Decimal("1000.00") * quantity,
        cost_of_goods_sold=Decimal("600.00") * quantity,
        gross_profit=Decimal("400.00") * quantity,
    )

    db.add(item)
    db.flush()

    return item


def get_payment_counts(report):
    return {
        item["payment_status"]: item["count"]
        for item in report["payment_statuses"]
    }


def get_finance_breakdown(report):
    return {
        item["payment_status"]: item
        for item in report["payment_status_breakdown"]
    }


# ---------------------------------------------------------
# ACCESS CONTROL TESTS
# ---------------------------------------------------------

def test_staff_cannot_access_reports(db, make_client):
    staff = create_test_user(
        db,
        "staff-reports-denied@example.com",
        STAFF,
    )

    with make_client(staff) as client:
        orders_response = client.get("/reports/orders")
        inventory_response = client.get("/reports/inventory")
        finance_response = client.get("/reports/finance")

    assert orders_response.status_code == 403
    assert inventory_response.status_code == 403
    assert finance_response.status_code == 403


def test_customer_cannot_access_reports(db, make_client):
    customer = create_test_user(
        db,
        "customer-reports-denied@example.com",
        CUSTOMER,
    )

    with make_client(customer) as client:
        response = client.get("/reports/orders")

    assert response.status_code == 403


def test_manager_can_access_all_reports(db, make_client):
    manager = create_test_user(
        db,
        "manager-reports-access@example.com",
        MANAGER,
    )

    with make_client(manager) as client:
        orders_response = client.get("/reports/orders")
        inventory_response = client.get("/reports/inventory")
        finance_response = client.get("/reports/finance")

    assert orders_response.status_code == 200
    assert inventory_response.status_code == 200
    assert finance_response.status_code == 200


# ---------------------------------------------------------
# ORDER REPORT TESTS
# ---------------------------------------------------------

def test_order_report_counts_orders_and_payment_statuses(
    db,
    make_client,
):
    manager = create_test_user(
        db,
        "manager-order-report@example.com",
        MANAGER,
    )

    customer = create_test_user(
        db,
        "customer-order-report@example.com",
        CUSTOMER,
    )

    with make_client(manager) as client:
        baseline_response = client.get("/reports/orders")

        assert baseline_response.status_code == 200

        baseline = baseline_response.json()
        baseline_payment_counts = get_payment_counts(baseline)

        create_test_order(
            db,
            customer,
            "REPORT-ORDER-001",
            payment_status="unpaid",
        )

        create_test_order(
            db,
            customer,
            "REPORT-ORDER-002",
            payment_status="paid",
        )

        response = client.get("/reports/orders")

    assert response.status_code == 200

    report = response.json()
    payment_counts = get_payment_counts(report)

    assert report["total_orders"] == baseline["total_orders"] + 2

    assert payment_counts["unpaid"] == (
        baseline_payment_counts.get("unpaid", 0) + 1
    )

    assert payment_counts["paid"] == (
        baseline_payment_counts.get("paid", 0) + 1
    )


def test_order_report_date_filter(db, make_client):
    manager = create_test_user(
        db,
        "manager-order-date@example.com",
        MANAGER,
    )

    customer = create_test_user(
        db,
        "customer-order-date@example.com",
        CUSTOMER,
    )

    date_params = {
        "date_from": "2026-02-01T00:00:00+00:00",
        "date_to": "2026-02-28T23:59:59+00:00",
    }

    with make_client(manager) as client:
        baseline_response = client.get(
            "/reports/orders",
            params=date_params,
        )

        assert baseline_response.status_code == 200

        baseline_count = baseline_response.json()["total_orders"]

        create_test_order(
            db,
            customer,
            "REPORT-DATE-OLD",
            created_at=datetime(
                2026, 1, 5, tzinfo=timezone.utc
            ),
        )

        create_test_order(
            db,
            customer,
            "REPORT-DATE-NEW",
            created_at=datetime(
                2026, 2, 5, tzinfo=timezone.utc
            ),
        )

        response = client.get(
            "/reports/orders",
            params=date_params,
        )

    assert response.status_code == 200
    assert response.json()["total_orders"] == baseline_count + 1


def test_order_report_rejects_invalid_date_range(
    db,
    make_client,
):
    manager = create_test_user(
        db,
        "manager-invalid-date@example.com",
        MANAGER,
    )

    with make_client(manager) as client:
        response = client.get(
            "/reports/orders",
            params={
                "date_from": "2026-02-20T00:00:00+00:00",
                "date_to": "2026-02-01T00:00:00+00:00",
            },
        )

    assert response.status_code == 400


# ---------------------------------------------------------
# INVENTORY REPORT TEST
# ---------------------------------------------------------

def test_inventory_report_calculates_active_reservations(
    db,
    make_client,
):
    manager = create_test_user(
        db,
        "manager-inventory-report@example.com",
        MANAGER,
    )

    customer = create_test_user(
        db,
        "customer-inventory-report@example.com",
        CUSTOMER,
    )

    with make_client(manager) as client:
        baseline_response = client.get("/reports/inventory")

        assert baseline_response.status_code == 200

        baseline = baseline_response.json()

        product = create_test_product(db)

        batch = InventoryBatch(
            product_id=product.id,
            quantity_received=10,
            quantity_remaining=7,
            unit_cost=Decimal("600.00"),
            supplier="Test Supplier",
            reference="REPORT-BATCH-001",
        )

        db.add(batch)
        db.flush()

        active_order = create_test_order(
            db,
            customer,
            "REPORT-RESERVATION-ACTIVE",
        )

        expired_order = create_test_order(
            db,
            customer,
            "REPORT-RESERVATION-EXPIRED",
        )

        active_item = create_test_order_item(
            db,
            active_order,
            product,
        )

        expired_item = create_test_order_item(
            db,
            expired_order,
            product,
        )

        now = datetime.now(timezone.utc)

        db.add_all(
            [
                InventoryReservation(
                    order_item_id=active_item.id,
                    inventory_batch_id=batch.id,
                    quantity=2,
                    unit_cost=Decimal("600.00"),
                    status="active",
                    expires_at=now + timedelta(hours=1),
                ),
                InventoryReservation(
                    order_item_id=expired_item.id,
                    inventory_batch_id=batch.id,
                    quantity=3,
                    unit_cost=Decimal("600.00"),
                    status="active",
                    expires_at=now - timedelta(hours=1),
                ),
            ]
        )

        db.flush()

        response = client.get("/reports/inventory")

    assert response.status_code == 200

    report = response.json()

    # Verify global totals against the original baseline.
    assert report["total_products"] == baseline["total_products"] + 1

    assert report["total_quantity_received"] == (
        baseline["total_quantity_received"] + 10
    )

    assert report["total_quantity_remaining"] == (
        baseline["total_quantity_remaining"] + 7
    )

    assert report["total_active_reserved_quantity"] == (
        baseline["total_active_reserved_quantity"] + 2
    )

    assert report["total_stock_deducted_not_sales"] == (
        baseline["total_stock_deducted_not_sales"] + 3
    )

    # Verify the exact product created by this test.
    product_report = next(
        item
        for item in report["products"]
        if item["product_id"] == product.id
    )

    assert product_report["quantity_received"] == 10
    assert product_report["quantity_remaining"] == 7
    assert product_report["active_reserved_quantity"] == 2
    assert product_report["stock_deducted_not_sales"] == 3


# ---------------------------------------------------------
# FINANCE REPORT TEST
# ---------------------------------------------------------

def test_finance_report_separates_paid_and_unpaid_orders(
    db,
    make_client,
):
    manager = create_test_user(
        db,
        "manager-finance-report@example.com",
        MANAGER,
    )

    customer = create_test_user(
        db,
        "customer-finance-report@example.com",
        CUSTOMER,
    )

    with make_client(manager) as client:
        baseline_response = client.get("/reports/finance")

        assert baseline_response.status_code == 200

        baseline = baseline_response.json()
        baseline_breakdown = get_finance_breakdown(baseline)

        paid_order = create_test_order(
            db,
            customer,
            "REPORT-FINANCE-PAID",
            payment_status="paid",
            revenue=Decimal("1000.00"),
            total_amount=Decimal("1200.00"),
        )

        create_test_order(
            db,
            customer,
            "REPORT-FINANCE-UNPAID",
            payment_status="unpaid",
            revenue=Decimal("500.00"),
            total_amount=Decimal("600.00"),
        )

        dispatch = DispatchLocation(
            code="REPORT-BRANCH",
            name="Reporting Test Branch",
            address_line="Test Street",
            city="Ilorin",
            state="Kwara",
            country="Nigeria",
            is_active=True,
            is_default=False,
        )

        db.add(dispatch)
        db.flush()

        delivery = OrderDelivery(
            order_id=paid_order.id,
            dispatch_location_id=dispatch.id,
            dispatch_location_name=dispatch.name,
            dispatch_address_line=dispatch.address_line,
            dispatch_city=dispatch.city,
            dispatch_state=dispatch.state,
            delivery_method="home_delivery",
            pricing_method="fixed_rate",
            recipient_name="Test Recipient",
            recipient_phone="08012345678",
            address_line="Customer Test Address",
            city="Ilorin",
            state="Kwara",
            delivery_fee=Decimal("200.00"),
            currency="NGN",
        )

        db.add(delivery)
        db.flush()

        response = client.get("/reports/finance")

    assert response.status_code == 200

    report = response.json()

    assert report["payment_verification_available"] is False

    assert report["orders_marked_paid"] == (
        baseline["orders_marked_paid"] + 1
    )

    assert Decimal(report["product_value_marked_paid"]) == (
        Decimal(baseline["product_value_marked_paid"])
        + Decimal("1000.00")
    )

    assert Decimal(report["delivery_fee_value_marked_paid"]) == (
        Decimal(baseline["delivery_fee_value_marked_paid"])
        + Decimal("200.00")
    )

    assert Decimal(report["total_order_value_marked_paid"]) == (
        Decimal(baseline["total_order_value_marked_paid"])
        + Decimal("1200.00")
    )

    breakdown = get_finance_breakdown(report)

    assert breakdown["paid"]["order_count"] == (
        baseline_breakdown.get("paid", {}).get("order_count", 0) + 1
    )

    assert breakdown["unpaid"]["order_count"] == (
        baseline_breakdown.get("unpaid", {}).get("order_count", 0) + 1
    )

    assert "verification" in report["data_note"].lower()
