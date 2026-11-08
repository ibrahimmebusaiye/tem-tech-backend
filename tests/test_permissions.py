
import pytest

from sqlalchemy import select

from app.database.session import SessionLocal
from app.models.role import Role, UserRole
from app.services.permission_service import (
    get_user_permissions,
    user_has_permission,
)
from app.core.roles import CUSTOMER


@pytest.fixture
def db():
    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def customer_user_id(db):
    """Find an existing customer account without modifying the database."""

    user_id = db.scalar(
        select(UserRole.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name == CUSTOMER)
        .limit(1)
    )

    assert user_id is not None, "No customer account found in the database."

    return user_id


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
