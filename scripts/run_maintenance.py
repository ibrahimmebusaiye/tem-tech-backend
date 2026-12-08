from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, or_

from app.database.session import SessionLocal
from app.models.email_verification import EmailVerification
from app.models.password_reset_token import PasswordResetToken
from app.models.user_session import UserSession
from app.services.inventory_reservation_service import expire_due_reservations


def main() -> None:
    now = datetime.now(UTC)

    with SessionLocal() as db:
        try:
            expired_reservations = expire_due_reservations(
                db,
                limit=500,
                now=now,
            )

            stale_verifications = db.execute(
                delete(EmailVerification).where(
                    EmailVerification.expires_at < now - timedelta(days=1)
                )
            ).rowcount or 0

            stale_reset_tokens = db.execute(
                delete(PasswordResetToken).where(
                    or_(
                        PasswordResetToken.used_at < now - timedelta(days=7),
                        PasswordResetToken.expires_at < now - timedelta(days=7),
                    )
                )
            ).rowcount or 0

            stale_sessions = db.execute(
                delete(UserSession).where(
                    UserSession.expires_at < now - timedelta(days=90),
                    or_(
                        UserSession.revoked_at.is_not(None),
                        UserSession.refresh_expires_at < now,
                        UserSession.refresh_token_hash.is_(None),
                    ),
                )
            ).rowcount or 0

            db.commit()
        except Exception:
            db.rollback()
            raise

    print(
        "Maintenance complete: "
        f"{expired_reservations} expired reservations; "
        f"{stale_verifications} verification records cleaned; "
        f"{stale_reset_tokens} password reset records cleaned; "
        f"{stale_sessions} old sessions cleaned."
    )


if __name__ == "__main__":
    main()
