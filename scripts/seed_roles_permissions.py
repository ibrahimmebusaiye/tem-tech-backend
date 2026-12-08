from app.database.session import SessionLocal
from app.services.permission_service import seed_roles_and_permissions


def main() -> None:
    with SessionLocal() as db:
        try:
            seed_roles_and_permissions(db)
            db.commit()
        except Exception:
            db.rollback()
            raise
    print("TEM-TECH roles and permissions synchronized.")


if __name__ == "__main__":
    main()
