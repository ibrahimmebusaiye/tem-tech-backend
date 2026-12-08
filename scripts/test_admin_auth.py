
import getpass
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.database.session import get_db
from app.schemas.auth import CustomerLoginRequest
from app.services.auth_service import authenticate_user


def main():
    db_generator = get_db()
    db = next(db_generator)

    try:
        print("\nTEM-TECH ADMIN LOGIN DIAGNOSTIC")
        print("--------------------------------")

        email = "temtech.company@gmail.com"
        password = getpass.getpass("Enter SUPER_ADMIN password: ")

        credentials = CustomerLoginRequest(
            email=email,
            password=password,
        )

        print("\nTesting authenticate_user()...")

        user = authenticate_user(db, credentials)

        print("\nAUTHENTICATION SUCCESS!")
        print("User ID:", user.id)
        print("Email:", user.email)
        print("Active:", user.is_active)
        print("Email verified:", user.is_email_verified)

    except Exception as exc:  # noqa: BLE001 - diagnostic script reports unexpected failures
        print("\nAUTHENTICATION FAILED")
        print("Error type:", type(exc).__name__)
        print("Error message:", str(exc))

    finally:
        db.close()
        db_generator.close()


if __name__ == "__main__":
    main()
