
import uuid

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.api.routes.enquiries import router as enquiries_router
from app.core.roles import CUSTOMER, STAFF, MANAGER
from app.database.session import engine, get_db
from app.models.role import Role, UserRole
from app.models.user import User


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


def create_test_user(db, email, role_name):
    role = db.scalar(
        select(Role).where(Role.name == role_name)
    )
    assert role is not None, f"Role '{role_name}' is missing."

    local_part, domain = email.rsplit("@", 1)
    unique_email = f"{local_part}-{uuid.uuid4().hex}@{domain}"

    user = User(
        first_name="Enquiry",
        last_name="Test",
        email=unique_email,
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


@pytest.fixture
def make_client(db):
    def create_client(user):
        app = FastAPI()
        app.include_router(enquiries_router)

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


def create_enquiry(client):
    return client.post(
        "/enquiries",
        json={
            "subject": "Order delivery question",
            "category": "Orders",
            "message": "Please help me check my order delivery.",
        },
    )


def test_customer_can_create_and_view_own_enquiry(db, make_client):
    customer = create_test_user(
        db,
        "enquiry-create-test@example.com",
        CUSTOMER,
    )

    with make_client(customer) as client:
        response = create_enquiry(client)

        assert response.status_code == 201

        enquiry = response.json()

        assert enquiry["customer_id"] == customer.id
        assert enquiry["status"] == "open"
        assert len(enquiry["messages"]) == 1
        assert enquiry["messages"][0]["sender_type"] == "customer"

        list_response = client.get("/enquiries/mine")

        assert list_response.status_code == 200
        assert list_response.json()["total"] == 1

        detail_response = client.get(
            f"/enquiries/{enquiry['id']}"
        )

        assert detail_response.status_code == 200
        assert detail_response.json()["id"] == enquiry["id"]


def test_customer_cannot_view_another_customers_enquiry(
    db,
    make_client,
):
    first_customer = create_test_user(
        db,
        "enquiry-owner-test@example.com",
        CUSTOMER,
    )

    second_customer = create_test_user(
        db,
        "enquiry-other-test@example.com",
        CUSTOMER,
    )

    with make_client(first_customer) as first_client:
        response = create_enquiry(first_client)
        assert response.status_code == 201
        enquiry_id = response.json()["id"]

    with make_client(second_customer) as second_client:
        response = second_client.get(
            f"/enquiries/{enquiry_id}"
        )

    assert response.status_code == 404


def test_customer_cannot_access_staff_enquiry_list(
    db,
    make_client,
):
    customer = create_test_user(
        db,
        "enquiry-staff-list-test@example.com",
        CUSTOMER,
    )

    with make_client(customer) as client:
        response = client.get("/enquiries")

    assert response.status_code == 403


def test_customer_can_reply_and_reopen_waiting_enquiry(
    db,
    make_client,
):
    customer = create_test_user(
        db,
        "enquiry-reply-customer@example.com",
        CUSTOMER,
    )

    staff = create_test_user(
        db,
        "enquiry-reply-staff@example.com",
        STAFF,
    )

    with make_client(customer) as customer_client:
        create_response = create_enquiry(customer_client)
        assert create_response.status_code == 201

        enquiry_id = create_response.json()["id"]

    with make_client(staff) as staff_client:
        status_response = staff_client.patch(
            f"/enquiries/{enquiry_id}/status",
            json={"status": "waiting_for_customer"},
        )

        assert status_response.status_code == 200

    with make_client(customer) as customer_client:
        reply_response = customer_client.post(
            f"/enquiries/{enquiry_id}/messages",
            json={"message": "Thank you. Here is my update."},
        )

    assert reply_response.status_code == 200
    assert reply_response.json()["status"] == "in_progress"
    assert len(reply_response.json()["messages"]) == 2
    assert reply_response.json()["messages"][-1]["sender_type"] == "customer"


def test_staff_can_view_and_reply_to_enquiries(db, make_client):
    customer = create_test_user(
        db,
        "enquiry-staff-reply-customer@example.com",
        CUSTOMER,
    )

    staff = create_test_user(
        db,
        "enquiry-staff-reply-test@example.com",
        STAFF,
    )

    with make_client(customer) as customer_client:
        create_response = create_enquiry(customer_client)
        assert create_response.status_code == 201

        enquiry_id = create_response.json()["id"]

    with make_client(staff) as staff_client:
        list_response = staff_client.get("/enquiries")

        assert list_response.status_code == 200
        assert list_response.json()["total"] == 1

        reply_response = staff_client.post(
            f"/enquiries/{enquiry_id}/messages",
            json={"message": "We are checking your order."},
        )

    assert reply_response.status_code == 200
    assert reply_response.json()["status"] == "waiting_for_customer"
    assert reply_response.json()["messages"][-1]["sender_type"] == "staff"


def test_staff_can_assign_enquiry_to_authorized_staff(
    db,
    make_client,
):
    customer = create_test_user(
        db,
        "enquiry-assignment-customer@example.com",
        CUSTOMER,
    )

    manager = create_test_user(
        db,
        "enquiry-assignment-manager@example.com",
        MANAGER,
    )

    target_staff = create_test_user(
        db,
        "enquiry-assignment-target@example.com",
        STAFF,
    )

    with make_client(customer) as customer_client:
        create_response = create_enquiry(customer_client)
        assert create_response.status_code == 201

        enquiry_id = create_response.json()["id"]

    with make_client(manager) as manager_client:
        response = manager_client.patch(
            f"/enquiries/{enquiry_id}/assignment",
            json={"assigned_to_id": target_staff.id},
        )

    assert response.status_code == 200
    assert response.json()["assigned_to_id"] == target_staff.id


def test_enquiry_cannot_be_assigned_to_customer(
    db,
    make_client,
):
    customer = create_test_user(
        db,
        "enquiry-invalid-assignment-customer@example.com",
        CUSTOMER,
    )

    another_customer = create_test_user(
        db,
        "enquiry-invalid-target@example.com",
        CUSTOMER,
    )

    staff = create_test_user(
        db,
        "enquiry-invalid-assignment-staff@example.com",
        STAFF,
    )

    with make_client(customer) as customer_client:
        create_response = create_enquiry(customer_client)
        assert create_response.status_code == 201

        enquiry_id = create_response.json()["id"]

    with make_client(staff) as staff_client:
        response = staff_client.patch(
            f"/enquiries/{enquiry_id}/assignment",
            json={"assigned_to_id": another_customer.id},
        )

    assert response.status_code == 422


def test_closed_enquiry_rejects_new_replies(db, make_client):
    customer = create_test_user(
        db,
        "enquiry-closed-customer@example.com",
        CUSTOMER,
    )

    staff = create_test_user(
        db,
        "enquiry-closed-staff@example.com",
        STAFF,
    )

    with make_client(customer) as customer_client:
        create_response = create_enquiry(customer_client)
        assert create_response.status_code == 201

        enquiry_id = create_response.json()["id"]

    with make_client(staff) as staff_client:
        status_response = staff_client.patch(
            f"/enquiries/{enquiry_id}/status",
            json={"status": "closed"},
        )

        assert status_response.status_code == 200

    with make_client(customer) as customer_client:
        reply_response = customer_client.post(
            f"/enquiries/{enquiry_id}/messages",
            json={"message": "I have another question."},
        )

    assert reply_response.status_code == 409


def test_invalid_enquiry_status_is_rejected(db, make_client):
    customer = create_test_user(
        db,
        "enquiry-invalid-status-customer@example.com",
        CUSTOMER,
    )

    staff = create_test_user(
        db,
        "enquiry-invalid-status-staff@example.com",
        STAFF,
    )

    with make_client(customer) as customer_client:
        create_response = create_enquiry(customer_client)
        assert create_response.status_code == 201

        enquiry_id = create_response.json()["id"]

    with make_client(staff) as staff_client:
        response = staff_client.patch(
            f"/enquiries/{enquiry_id}/status",
            json={"status": "pending"},
        )

    assert response.status_code == 422
