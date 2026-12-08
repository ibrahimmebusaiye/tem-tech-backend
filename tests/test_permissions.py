
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.roles import CUSTOMER
from app.database.session import SessionLocal
from app.models.role import Role, UserRole
from app.models.user import User
from app.services.permission_service import (
    get_user_permissions,
    user_has_permission,
)


@pytest.fixture
def db():
    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def customer_user_id(db):
    role = db.scalar(
        select(Role).where(Role.name == CUSTOMER)
    )
    assert role is not None

    user = User(
        first_name="Test",
        last_name="Customer",
        email=f"permission-test-{uuid4().hex}@example.com",
        password_hash="test-password-hash",
        is_active=True,
        is_email_verified=True,
    )
    db.add(user)
    db.flush()

    db.add(UserRole(user_id=user.id, role_id=role.id))
    db.flush()

    return user.id


def test_customer_can_view_products(db, customer_user_id):
    assert user_has_permission(
        db,
        customer_user_id,
        "product:view",
    ) is True


def test_customer_cannot_view_finances(db, customer_user_id):
    assert user_has_permission(
        db,
        customer_user_id,
        "finance:view",
    ) is False


def test_customer_permissions_are_returned_as_a_set(
    db,
    customer_user_id,
):
    permissions = get_user_permissions(db, customer_user_id)

    assert isinstance(permissions, set)
    assert "product:view" in permissions
    assert "order:view_own" in permissions


def test_unknown_permission_is_denied(db, customer_user_id):
    assert user_has_permission(
        db,
        customer_user_id,
        "unknown:permission",
    ) is False


def test_nonexistent_user_has_no_permissions(db):
    assert get_user_permissions(db, 999999) == set()
