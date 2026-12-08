
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.api.routes.super_admin import router as super_admin_router
from app.core.roles import CUSTOMER, SUPER_ADMIN
from app.database.session import engine, get_db
from app.models.role import Role, UserRole
from app.models.user import User
from app.services.permission_service import seed_roles_and_permissions


@pytest.fixture
def db():
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
    )

    try:
        seed_roles_and_permissions(session)
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def create_test_user(db, email, role_name):
    role = db.scalar(
        select(Role).where(Role.name == role_name)
    )
    assert role is not None, f"Role '{role_name}' is missing."

    user = User(
        first_name="Dashboard",
        last_name="Test",
        email=email,
        password_hash="test-password-hash",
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


def make_client(db, user):
    app = FastAPI()
    app.include_router(super_admin_router)

    def override_current_user():
        return user

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[get_db] = override_db

    return TestClient(app)


def test_super_admin_can_view_dashboard_overview(db):
    super_admin = create_test_user(
        db,
        "dashboard-super-admin-test@example.com",
        SUPER_ADMIN,
    )

    with make_client(db, super_admin) as client:
        response = client.get("/super-admin/dashboard/overview")

    assert response.status_code == 200

    payload = response.json()

    # Verify all dashboard sections.
    assert set(payload) == {
        "users",
        "orders",
        "products",
        "engineer_applications",
        "enquiries",
        "repair_requests",
        "contact_messages",
        "inventory",
        "finance_summary",
        "analytics_summary",
    }

    # Users summary.
    assert set(payload["users"]) == {
        "total",
        "active",
        "inactive",
        "verified",
        "unverified",
        "by_role",
    }

    assert payload["users"]["total"] >= 1
    assert payload["users"]["by_role"][SUPER_ADMIN] >= 1

    # Orders summary.
    assert set(payload["orders"]) == {
        "total",
        "by_status",
        "by_payment_status",
    }

    # Products summary.
    assert set(payload["products"]) == {
        "total",
        "active",
        "inactive",
    }

    # Engineer applications summary.
    assert set(payload["engineer_applications"]) == {
        "total",
        "by_status",
    }

    # Enquiries summary.
    assert set(payload["enquiries"]) == {
        "total",
        "by_status",
    }

    # Repair requests summary.
    assert set(payload["repair_requests"]) == {
        "total",
        "by_status",
    }

    # Contact messages summary.
    assert set(payload["contact_messages"]) == {
        "total",
        "by_status",
    }

    # Inventory summary.
    assert set(payload["inventory"]) == {
        "low_stock_products",
    }

    assert isinstance(
        payload["inventory"]["low_stock_products"],
        int,
    )

    # Finance and analytics summaries.
    assert isinstance(payload["finance_summary"], dict)
    assert isinstance(payload["analytics_summary"], dict)

    assert set(payload["finance_summary"]) == {
        "date_from",
        "date_to",
        "payment_verification_available",
        "orders_marked_paid",
        "product_value_marked_paid",
        "delivery_fee_value_marked_paid",
        "total_order_value_marked_paid",
        "verified_payment_count",
        "verified_payment_total",
        "processed_refund_total",
        "net_verified_receipts",
        "paid_order_cost_of_goods_sold",
        "paid_order_gross_profit",
        "recorded_expenses",
        "operating_result_before_refunds",
        "payment_status_breakdown",
        "data_note",
    }


def test_customer_cannot_view_super_admin_dashboard_overview(db):
    customer = create_test_user(
        db,
        "dashboard-customer-test@example.com",
        CUSTOMER,
    )

    with make_client(db, customer) as client:
        response = client.get("/super-admin/dashboard/overview")

    assert response.status_code == 403
