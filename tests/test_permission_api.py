
import pytest

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.dependencies.auth import get_current_user
from app.api.dependencies.permissions import require_permission
from app.database.session import SessionLocal, get_db
from app.models.role import Role, UserRole
from app.models.user import User
from app.core.roles import CUSTOMER


@pytest.fixture
def db():
    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def customer_user(db):
    return db.scalar(
        select(User)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name == CUSTOMER)
        .limit(1)
    )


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
