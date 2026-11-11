
import uuid
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import get_current_user
from app.api.routes.products import router
from app.core.roles import (
    CUSTOMER,
    ENGINEER,
    STAFF,
    MANAGER,
    ADMIN,
    SUPER_ADMIN,
)
from app.database.session import get_db
from app.models.engineer_application import EngineerApplication
from app.models.product import Product
from app.models.role import Role, UserRole
from app.models.user import User
from sqlalchemy import select


@pytest.fixture
def db():
    from app.database.session import engine

    connection = engine.connect()
    transaction = connection.begin()

    test_db = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
    )

    try:
        yield test_db
    finally:
        test_db.close()
        transaction.rollback()
        connection.close()


def create_user(db, role_name):
    role = db.scalar(
        select(Role).where(Role.name == role_name)
    )
    assert role is not None

    unique_id = uuid.uuid4().hex

    user = User(
        first_name="Product",
        last_name="Test",
        email=f"{unique_id}@example.com",
        password_hash="test-password-hash",
        phone=f"080{unique_id[:8]}",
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


def create_product(db, is_active=True):
    unique_id = uuid.uuid4().hex[:12]

    product = Product(
        sku=f"TEST-{unique_id}",
        name="Test Phone Screen",
        description="Product API test item",
        category="Phone Screens",
        price=Decimal("25000.00"),
        engineer_price=Decimal("20000.00"),
        image_url=None,
        is_active=is_active,
    )

    db.add(product)
    db.flush()

    return product


def create_client(db, user):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    def override_current_user():
        return user

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[get_db] = override_db

    return TestClient(app)


def approve_engineer_application(db, user):
    application = EngineerApplication(
        user_id=user.id,
        full_name="Test Engineer",
        email=user.email,
        phone=user.phone,
        business_name="Test Repair Shop",
        business_location="Ilorin, Kwara State",
        repair_experience="5 years",
        selfie_path="test/selfie.jpg",
        status="approved",
    )

    db.add(application)
    db.flush()

    return application


def test_customer_cannot_see_engineer_price(db):
    user = create_user(db, CUSTOMER)
    product = create_product(db)

    client = create_client(db, user)

    response = client.get("/api/v1/products")

    assert response.status_code == 200

    result = next(
        item for item in response.json()
        if item["id"] == product.id
    )

    assert result["engineer_price"] is None


def test_approved_engineer_can_see_engineer_price(db):
    user = create_user(db, ENGINEER)
    approve_engineer_application(db, user)

    product = create_product(db)
    client = create_client(db, user)

    response = client.get("/api/v1/products")

    assert response.status_code == 200

    result = next(
        item for item in response.json()
        if item["id"] == product.id
    )

    assert Decimal(result["engineer_price"]) == Decimal("20000.00")


def test_unapproved_engineer_cannot_see_engineer_price(db):
    user = create_user(db, ENGINEER)
    product = create_product(db)

    client = create_client(db, user)

    response = client.get("/api/v1/products")

    assert response.status_code == 200

    result = next(
        item for item in response.json()
        if item["id"] == product.id
    )

    assert result["engineer_price"] is None


def test_staff_can_create_product(db):
    user = create_user(db, STAFF)
    client = create_client(db, user)

    response = client.post(
        "/api/v1/products",
        json={
            "sku": f"NEW-{uuid.uuid4().hex[:12]}",
            "name": "New Test Product",
            "description": "Created through the API",
            "category": "Accessories",
            "price": "15000.00",
            "engineer_price": "12000.00",
            "image_url": None,
        },
    )

    assert response.status_code == 201
    assert response.json()["name"] == "New Test Product"


def test_customer_cannot_create_product(db):
    user = create_user(db, CUSTOMER)
    client = create_client(db, user)

    response = client.post(
        "/api/v1/products",
        json={
            "sku": f"NEW-{uuid.uuid4().hex[:12]}",
            "name": "Unauthorized Product",
            "category": "Accessories",
            "price": "15000.00",
            "engineer_price": "12000.00",
        },
    )

    assert response.status_code == 403


def test_customer_cannot_list_inactive_products(db):
    user = create_user(db, CUSTOMER)
    create_product(db, is_active=False)

    client = create_client(db, user)

    response = client.get(
        "/api/v1/products?include_inactive=true"
    )

    assert response.status_code == 403


def test_approved_engineer_cannot_list_inactive_products(db):
    user = create_user(db, ENGINEER)
    approve_engineer_application(db, user)
    create_product(db, is_active=False)

    client = create_client(db, user)

    response = client.get(
        "/api/v1/products?include_inactive=true"
    )

    assert response.status_code == 403


def test_manager_can_list_inactive_products(db):
    user = create_user(db, MANAGER)
    product = create_product(db, is_active=False)

    client = create_client(db, user)

    response = client.get(
        "/api/v1/products?include_inactive=true"
    )

    assert response.status_code == 200

    product_ids = [
        item["id"] for item in response.json()
    ]

    assert product.id in product_ids


def test_customer_cannot_view_inactive_product_detail(db):
    user = create_user(db, CUSTOMER)
    product = create_product(db, is_active=False)

    client = create_client(db, user)

    response = client.get(
        f"/api/v1/products/{product.id}"
    )

    assert response.status_code == 404


def test_approved_engineer_cannot_view_inactive_product_detail(db):
    user = create_user(db, ENGINEER)
    approve_engineer_application(db, user)
    product = create_product(db, is_active=False)

    client = create_client(db, user)

    response = client.get(
        f"/api/v1/products/{product.id}"
    )

    assert response.status_code == 404


def test_manager_can_reactivate_product(db):
    user = create_user(db, MANAGER)
    product = create_product(db, is_active=False)

    client = create_client(db, user)

    response = client.patch(
        f"/api/v1/products/{product.id}",
        json={"is_active": True},
    )

    assert response.status_code == 200
    assert response.json()["is_active"] is True
