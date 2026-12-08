import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


import getpass
import re
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.roles import SUPER_ADMIN
from app.database.session import get_db
from app.models.role import Role, UserRole
from app.models.system_setting import SystemSetting
from app.models.user import User
from app.services.security import hash_password

BOOTSTRAP_KEY = "initial_super_admin_bootstrap_completed"


def validate_name(value: str, field: str) -> str:
    value = value.strip()

    if len(value) < 2 or len(value) > 100:
        raise ValueError(
            f"{field} must contain between 2 and 100 characters."
        )

    if any(character.isdigit() for character in value):
        raise ValueError(f"{field} cannot contain numbers.")

    return value


def validate_password(password: str) -> None:
    if len(password) < 12 or len(password) > 128:
        raise ValueError(
            "Password must contain between 12 and 128 characters."
        )

    if not re.search(r"[A-Z]", password):
        raise ValueError("Password needs an uppercase letter.")

    if not re.search(r"[a-z]", password):
        raise ValueError("Password needs a lowercase letter.")

    if not re.search(r"\d", password):
        raise ValueError("Password needs a number.")

    if not re.search(r"[^A-Za-z0-9]", password):
        raise ValueError("Password needs a special character.")


def bootstrap_super_admin() -> None:
    print("\nTEM-TECH INITIAL SUPER_ADMIN SETUP")
    print("----------------------------------")

    first_name = validate_name(
        input("First name: "),
        "First name",
    )

    last_name = validate_name(
        input("Last name: "),
        "Last name",
    )

    email = input("Administrator email: ").strip().lower()

    try:
        email = str(TypeAdapter(EmailStr).validate_python(email))
    except ValidationError as exc:
        raise ValueError("Please enter a valid email address.") from exc

    password = getpass.getpass("Create password: ")
    validate_password(password)

    confirmation = getpass.getpass("Confirm password: ")

    if password != confirmation:
        raise ValueError("The passwords do not match.")

    db_generator = get_db()
    db = next(db_generator)

    try:
        # Refuse to run if initial setup was already completed.
        existing_setup = db.scalar(
            select(SystemSetting.id).where(
                SystemSetting.key == BOOTSTRAP_KEY
            )
        )

        if existing_setup is not None:
            raise ValueError(
                "Initial SUPER_ADMIN setup has already been completed."
            )

        # Refuse to create another initial administrator if one exists.
        existing_super_admin = db.scalar(
            select(UserRole.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(Role.name == SUPER_ADMIN)
            .limit(1)
        )

        if existing_super_admin is not None:
            raise ValueError(
                "A SUPER_ADMIN account already exists."
            )

        # Never overwrite or promote an existing account.
        existing_user = db.scalar(
            select(User.id).where(User.email == email)
        )

        if existing_user is not None:
            raise ValueError(
                "An account already uses this email address. "
                "Choose a different email."
            )

        role = db.scalar(
            select(Role).where(Role.name == SUPER_ADMIN)
        )

        if role is None:
            raise RuntimeError(
                "SUPER_ADMIN role is missing. "
                "Run the application's role initialization first."
            )

        user = User(
            first_name=first_name,
            last_name=last_name,
            email=email,
            password_hash=hash_password(password),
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

        # Record successful bootstrap in the same transaction.
        db.add(
            SystemSetting(
                key=BOOTSTRAP_KEY,
                value="completed",
                description=(
                    "Initial SUPER_ADMIN account provisioning completed."
                ),
                updated_by_id=user.id,
            )
        )

        db.commit()

        print("\nSUCCESS!")
        print("Initial SUPER_ADMIN account created.")
        print(f"Administrator email: {email}")
        print("You can now log in through /api/v1/auth/login.")

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
        db_generator.close()


if __name__ == "__main__":
    try:
        bootstrap_super_admin()

    except (ValueError, RuntimeError) as exc:
        print(f"\nSETUP NOT COMPLETED: {exc}")
        sys.exit(1)

    except IntegrityError:
        print(
            "\nSETUP NOT COMPLETED: A database constraint was violated. "
            "Check whether another setup process or account creation "
            "occurred."
        )
        sys.exit(1)

    except Exception:  # noqa: BLE001 - report unexpected setup failures safely
        print(
            "\nSETUP NOT COMPLETED: An unexpected error occurred. "
            "No partial account creation was committed."
        )
        sys.exit(1)
