
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.roles import ALL_ROLES, CUSTOMER
from app.models.role import Role, UserRole
from app.models.user import User
from app.schemas.auth import (
    CustomerLoginRequest,
    CustomerRegisterRequest,
)
from app.services.security import hash_password, verify_password


def register_customer(
    db: Session,
    registration: CustomerRegisterRequest,
) -> User:
    """Create a customer account and assign the customer role."""

    normalized_email = str(registration.email).strip().lower()

    existing_user = db.scalar(
        select(User).where(User.email == normalized_email)
    )

    if existing_user is not None:
        raise ValueError("An account with this email already exists.")

    customer_role = db.scalar(
        select(Role).where(Role.name == CUSTOMER)
    )

    if customer_role is None:
        raise RuntimeError(
            "The customer role has not been initialized."
        )

    user = User(
        first_name=registration.first_name,
        last_name=registration.last_name,
        email=normalized_email,
        password_hash=hash_password(registration.password),
        phone=registration.phone,
        is_active=True,
        is_email_verified=False,
    )

    try:
        db.add(user)
        db.flush()

        db.add(
            UserRole(
                user_id=user.id,
                role_id=customer_role.id,
            )
        )

        db.commit()
        db.refresh(user)

        return user

    except Exception:
        db.rollback()
        raise


def authenticate_user(
    db: Session,
    login: CustomerLoginRequest,
) -> User:
    """
    Authenticate any valid TEM-TECH account.

    The account's actual roles are loaded from the database.
    Users cannot select or claim their own roles during login.
    """

    normalized_email = str(login.email).strip().lower()

    user = db.scalar(
        select(User).where(User.email == normalized_email)
    )

    # Use the same error for unknown emails and incorrect passwords.
    if user is None or not verify_password(
        login.password,
        user.password_hash,
    ):
        raise ValueError("Invalid email or password.")

    if not user.is_active:
        raise PermissionError("This account is inactive.")

    if not user.is_email_verified:
        raise PermissionError(
            "Please verify your email address before logging in."
        )

    assigned_roles = set(
        db.scalars(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user.id)
        ).all()
    )

    valid_roles = assigned_roles.intersection(ALL_ROLES)

    if not valid_roles:
        raise PermissionError(
            "This account does not have a valid TEM-TECH role."
        )

    return user


def authenticate_customer(
    db: Session,
    login: CustomerLoginRequest,
) -> User:
    """
    Backward-compatible customer-only authentication.
    """

    user = authenticate_user(db, login)

    customer_role = db.scalar(
        select(Role).where(Role.name == CUSTOMER)
    )

    if customer_role is None:
        raise RuntimeError(
            "The customer role has not been initialized."
        )

    customer_assignment = db.scalar(
        select(UserRole).where(
            UserRole.user_id == user.id,
            UserRole.role_id == customer_role.id,
        )
    )

    if customer_assignment is None:
        raise PermissionError(
            "This account is not registered as a customer."
        )

    return user

def get_user_roles(
    db: Session,
    user_id: int,
) -> list[str]:
    """Return the account's assigned, recognized roles."""

    assigned_roles = db.scalars(
        select(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
    ).all()

    return sorted(
        set(assigned_roles).intersection(ALL_ROLES)
    )