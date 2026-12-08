
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.dependencies.auth import get_current_user
from app.api.dependencies.permissions import require_permission
from app.core.roles import CUSTOMER
from app.database.session import SessionLocal, get_db
from app.models.role import Role, UserRole
from app.models.user import User


@pytest.fixture
def db():
    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def customer_user(db):
    role = db.scalar(
        select(Role).where(Role.name == CUSTOMER)
    )
    assert role is not None

    user = User(
        first_name="Test",
        last_name="Customer",
        email=f"permission-api-{uuid4().hex}@example.com",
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
def client(db, customer_user):
    assert customer_user is not None, "No customer account found."

    app = FastAPI()

    app.get("/products")(
        lambda user=Depends(
            require_permission("product:view")
        ): {"message": "Product access granted"}
    )

    app.get("/finance")(
        lambda user=Depends(
            require_permission("finance:view")
        ): {"message": "Finance access granted"}
    )

    def override_current_user():
        return customer_user

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[get_db] = override_db

    with TestClient(app) as test_client:
        yield test_client


def test_customer_can_access_products(client):
    response = client.get("/products")

    assert response.status_code == 200
    assert response.json()["message"] == "Product access granted"


def test_customer_cannot_access_finance(client):
    response = client.get("/finance")

    assert response.status_code == 403


def test_missing_authentication_is_rejected():
    app = FastAPI()

    app.get("/products")(
        lambda user=Depends(
            require_permission("product:view")
        ): {"message": "Product access granted"}
    )

    with TestClient(app) as test_client:
        response = test_client.get("/products")

    assert response.status_code == 401
