
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.roles import MANAGER, STAFF, SUPER_ADMIN
from app.database.session import engine
from app.models.role import Role, UserRole
from app.models.user import User
from app.services.staff_service import update_staff


@pytest.fixture
def db():
    connection = engine.connect()

    # Keep all test changes inside an outer transaction.
    connection.exec_driver_sql("BEGIN")
    outer_transaction = connection.get_transaction()

    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
    )

    try:
        yield session
    finally:
        session.close()

        if outer_transaction is not None and outer_transaction.is_active:
            outer_transaction.rollback()

        connection.close()


def create_test_user(db, email, role_name):
    role = db.scalar(
        select(Role).where(Role.name == role_name)
    )
    assert role is not None, f"Role '{role_name}' is missing."

    # Give every test user a unique email address.
    local_part, domain = email.rsplit("@", 1)
    unique_email = f"{local_part}-{uuid.uuid4().hex}@{domain}"

    user = User(
        first_name="Test",
        last_name="User",
        email=unique_email,
        password_hash="test-password-hash",
        is_active=True,
        is_email_verified=True,
    )

    db.add(user)
    db.flush()

    db.add(UserRole(user_id=user.id, role_id=role.id))
    db.flush()

    return user


def get_staff_role_names(db, user_id):
    return set(
        db.scalars(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                UserRole.user_id == user_id,
                Role.name.in_({STAFF, MANAGER}),
            )
        ).all()
    )


def test_staff_cannot_deactivate_their_own_account(db):
    user = create_test_user(
        db,
        "self-deactivate-test@example.com",
        STAFF,
    )

    from app.schemas.staff import StaffUpdate

    with pytest.raises(
        ValueError,
        match="cannot deactivate your own account",
    ):
        update_staff(
            db,
            user.id,
            StaffUpdate(is_active=False),
            acting_user_id=user.id,
        )


def test_staff_cannot_change_their_own_role(db):
    user = create_test_user(
        db,
        "self-role-test@example.com",
        STAFF,
    )

    from app.schemas.staff import StaffUpdate

    with pytest.raises(
        ValueError,
        match="cannot change your own staff role",
    ):
        update_staff(
            db,
            user.id,
            StaffUpdate(role=MANAGER),
            acting_user_id=user.id,
        )


def test_role_update_leaves_exactly_one_staff_role(db):
    manager = create_test_user(
        db,
        "role-actor-test@example.com",
        SUPER_ADMIN,
    )

    target = create_test_user(
        db,
        "role-target-test@example.com",
        STAFF,
    )

    manager_role = db.scalar(
        select(Role).where(Role.name == MANAGER)
    )
    assert manager_role is not None

    # Simulate an account with an accidental duplicate staff-role assignment.
    db.add(UserRole(user_id=target.id, role_id=manager_role.id))
    db.flush()

    from app.schemas.staff import StaffUpdate

    result = update_staff(
        db,
        target.id,
        StaffUpdate(role=STAFF),
        acting_user_id=manager.id,
    )

    assert result["role"] == STAFF
    assert get_staff_role_names(db, target.id) == {STAFF}


def test_duplicate_staff_email_is_rejected(db):
    from app.schemas.staff import StaffCreate
    from app.services.staff_service import create_staff

    existing = create_test_user(
        db,
        "duplicate-staff-test@example.com",
        STAFF,
    )

    inviter = create_test_user(
        db,
        "duplicate-staff-inviter@example.com",
        SUPER_ADMIN,
    )

    payload = StaffCreate(
        first_name="Duplicate",
        last_name="User",
        email=existing.email,
        role=STAFF,
    )

    with pytest.raises(
        ValueError,
        match="account with this email already exists",
    ):
        create_staff(
            db,
            payload,
            invited_by_user_id=inviter.id,
        )
