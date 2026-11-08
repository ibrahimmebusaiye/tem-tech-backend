import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.dependencies.auth import get_current_user
from app.api.routes.staff import router as staff_router
from app.core.roles import (
    CUSTOMER,
    STAFF,
    MANAGER,
    ADMIN,
    SUPER_ADMIN,
)
from app.database.session import engine, get_db
from app.models.role import Role, UserRole
from app.models.user import User
from app.services.permission_service import seed_roles_and_permissions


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
        first_name="API",
        last_name="Test",
        email=email,
        password_hash="test-password-hash",
        is_active=True,
        is_email_verified=True,
    )

    db.add(user)
    db.flush()

    db.add(UserRole(user_id=user.id, role_id=role.id))
    db.flush()

    return user


@pytest.fixture
def make_client(db):
    def create_client(user):
        app = FastAPI()
        app.include_router(staff_router)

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


def staff_payload(role, email):
    return {
        "first_name": "New",
        "last_name": "Account",
        "email": email,
        "password": "StrongTestPassword123!",
        "role": role,
    }


def test_customer_cannot_view_staff_list(db, make_client):
    customer = create_test_user(
        db,
        "api-customer-view-test@example.com",
        CUSTOMER,
    )

    with make_client(customer) as client:
        response = client.get("/staff")

    assert response.status_code == 403


def test_customer_cannot_create_staff(db, make_client):
    customer = create_test_user(
        db,
        "api-customer-create-test@example.com",
        CUSTOMER,
    )

    with make_client(customer) as client:
        response = client.post(
            "/staff",
            json=staff_payload(
                STAFF,
                "unauthorized-staff-test@example.com",
            ),
        )

    assert response.status_code == 403


def test_staff_can_view_staff_list(db, make_client):
    staff_user = create_test_user(
        db,
        "api-staff-view-test@example.com",
        STAFF,
    )

    with make_client(staff_user) as client:
        response = client.get("/staff")

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_staff_cannot_create_staff(db, make_client):
    staff_user = create_test_user(
        db,
        "api-staff-create-test@example.com",
        STAFF,
    )

    with make_client(staff_user) as client:
        response = client.post(
            "/staff",
            json=staff_payload(
                STAFF,
                "staff-create-denied-test@example.com",
            ),
        )

    assert response.status_code == 403


def test_manager_can_view_staff_list(db, make_client):
    manager = create_test_user(
        db,
        "api-manager-view-test@example.com",
        MANAGER,
    )

    with make_client(manager) as client:
        response = client.get("/staff")

    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.parametrize(
    "target_role",
    [STAFF, MANAGER, ADMIN],
)
def test_admin_cannot_create_privileged_accounts(
    db,
    make_client,
    target_role,
):
    admin = create_test_user(
        db,
        "api-admin-create-test@example.com",
        ADMIN,
    )

    with make_client(admin) as client:
        response = client.post(
            "/staff",
            json=staff_payload(
                target_role,
                f"admin-denied-{target_role}@example.com",
            ),
        )

    assert response.status_code == 403


def test_manager_cannot_create_privileged_accounts(db, make_client):
    manager = create_test_user(
        db,
        "api-manager-create-test@example.com",
        MANAGER,
    )

    with make_client(manager) as client:
        response = client.post(
            "/staff",
            json=staff_payload(
                STAFF,
                "manager-denied-create@example.com",
            ),
        )

    assert response.status_code == 403



@pytest.mark.parametrize(
    "target_role",
    [STAFF, MANAGER, ADMIN],
)
def test_super_admin_can_create_managed_accounts(
    db,
    make_client,
    target_role,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.services.staff_service.send_staff_invitation_email",
        lambda **kwargs: None,
    )

    super_admin = create_test_user(
        db,
        "api-super-admin-create-test@example.com",
        SUPER_ADMIN,
    )

    with make_client(super_admin) as client:
        response = client.post(
            "/staff",
            json=staff_payload(
                target_role,
                f"super-admin-created-{target_role}@example.com",
            ),
        )

    assert response.status_code == 201


def test_super_admin_cannot_create_another_super_admin(
    db,
    make_client,
):
    super_admin = create_test_user(
        db,
        "api-super-admin-no-elevation-test@example.com",
        SUPER_ADMIN,
    )

    with make_client(super_admin) as client:
        response = client.post(
            "/staff",
            json=staff_payload(
                SUPER_ADMIN,
                "another-super-admin@example.com",
            ),
        )

    assert response.status_code == 422


def test_admin_cannot_update_staff_account(db, make_client):
    admin = create_test_user(
        db,
        "api-admin-update-test@example.com",
        ADMIN,
    )

    target = create_test_user(
        db,
        "api-admin-update-target@example.com",
        STAFF,
    )

    with make_client(admin) as client:
        response = client.patch(
            f"/staff/{target.id}",
            json={"role": MANAGER},
        )

    assert response.status_code == 403