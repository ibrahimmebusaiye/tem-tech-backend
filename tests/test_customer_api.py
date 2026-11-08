
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.dependencies.auth import get_current_user
from app.api.routes.customers import router as customers_router
from app.core.roles import CUSTOMER, STAFF, MANAGER
from app.database.session import engine, get_db
from app.models.role import Role, UserRole
from app.models.user import User


@pytest.fixture
def db():
    connection = engine.connect()
    transaction = connection.begin()

    from sqlalchemy.orm import Session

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


def create_test_user(db, email, role_name, active=True):
    role = db.scalar(
        select(Role).where(Role.name == role_name)
    )
    assert role is not None

    user = User(
        first_name="Customer",
        last_name="Test",
        email=email,
        password_hash="test-password-hash",
        phone="08012345678",
        is_active=active,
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
        app.include_router(customers_router)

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


def test_customer_cannot_view_customer_list(db, make_client):
    customer = create_test_user(
        db,
        "customer-denied@example.com",
        CUSTOMER,
    )

    with make_client(customer) as client:
        response = client.get("/customers")

    assert response.status_code == 403


def test_staff_can_view_customer_list(db, make_client):
    staff = create_test_user(
        db,
        "staff-customer-view@example.com",
        STAFF,
    )

    customer = create_test_user(
        db,
        "customer-visible@example.com",
        CUSTOMER,
    )

    with make_client(staff) as client:
        response = client.get("/customers")

    assert response.status_code == 200

    results = response.json()

    assert any(
        item["id"] == customer.id
        for item in results
    )

    assert all(
        "password_hash" not in item
        for item in results
    )


def test_customer_search_by_email(db, make_client):
    staff = create_test_user(
        db,
        "staff-search@example.com",
        STAFF,
    )

    customer = create_test_user(
        db,
        "unique-search-customer@example.com",
        CUSTOMER,
    )

    with make_client(staff) as client:
        response = client.get(
            "/customers",
            params={"search": "unique-search-customer"},
        )

    assert response.status_code == 200

    results = response.json()

    assert len(results) == 1
    assert results[0]["id"] == customer.id


def test_staff_can_view_customer_profile(db, make_client):
    staff = create_test_user(
        db,
        "staff-profile@example.com",
        STAFF,
    )

    customer = create_test_user(
        db,
        "customer-profile@example.com",
        CUSTOMER,
    )

    with make_client(staff) as client:
        response = client.get(
            f"/customers/{customer.id}"
        )

    assert response.status_code == 200
    assert response.json()["id"] == customer.id


def test_non_customer_profile_returns_404(db, make_client):
    staff = create_test_user(
        db,
        "staff-target@example.com",
        STAFF,
    )

    manager = create_test_user(
        db,
        "manager-target@example.com",
        MANAGER,
    )

    with make_client(manager) as client:
        response = client.get(
            f"/customers/{staff.id}"
        )

    assert response.status_code == 404


def test_staff_cannot_update_customer(db, make_client):
    staff = create_test_user(
        db,
        "staff-update-denied@example.com",
        STAFF,
    )

    customer = create_test_user(
        db,
        "customer-update-denied@example.com",
        CUSTOMER,
    )

    with make_client(staff) as client:
        response = client.patch(
            f"/customers/{customer.id}",
            json={"is_active": False},
        )

    assert response.status_code == 403


def test_manager_can_update_customer(db, make_client):
    manager = create_test_user(
        db,
        "manager-update@example.com",
        MANAGER,
    )

    customer = create_test_user(
        db,
        "customer-update@example.com",
        CUSTOMER,
    )

    with make_client(manager) as client:
        response = client.patch(
            f"/customers/{customer.id}",
            json={
                "first_name": "Updated",
                "phone": "08099999999",
            },
        )

    assert response.status_code == 200
    assert response.json()["first_name"] == "Updated"
    assert response.json()["phone"] == "08099999999"


def test_manager_can_deactivate_customer(db, make_client):
    manager = create_test_user(
        db,
        "manager-deactivate@example.com",
        MANAGER,
    )

    customer = create_test_user(
        db,
        "customer-deactivate@example.com",
        CUSTOMER,
    )

    with make_client(manager) as client:
        response = client.patch(
            f"/customers/{customer.id}",
            json={"is_active": False},
        )

    assert response.status_code == 200
    assert response.json()["is_active"] is False


def test_customer_order_history_returns_list(db, make_client):
    staff = create_test_user(
        db,
        "staff-order-history@example.com",
        STAFF,
    )

    customer = create_test_user(
        db,
        "customer-order-history@example.com",
        CUSTOMER,
    )

    with make_client(staff) as client:
        response = client.get(
            f"/customers/{customer.id}/orders"
        )

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_customer_statistics_endpoint(db, make_client):
    manager = create_test_user(
        db,
        "manager-statistics@example.com",
        MANAGER,
    )

    create_test_user(
        db,
        "customer-active-statistics@example.com",
        CUSTOMER,
        active=True,
    )

    create_test_user(
        db,
        "customer-inactive-statistics@example.com",
        CUSTOMER,
        active=False,
    )

    with make_client(manager) as client:
        response = client.get("/customers/statistics")

    assert response.status_code == 200

    statistics = response.json()

    assert statistics["total_customers"] >= 2
    assert statistics["active_customers"] >= 1
    assert statistics["inactive_customers"] >= 1
    assert (
        statistics["total_customers"]
        == statistics["active_customers"]
        + statistics["inactive_customers"]
    )
