
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.email_verification import EmailVerification
from app.models.user import User


CODE_EXPIRY_MINUTES = 5
MAX_VERIFICATION_ATTEMPTS = 5


def hash_verification_code(code: str) -> str:
    """Return a SHA-256 hash of a verification code."""
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def create_verification_code(
    db: Session,
    user: User,
) -> str:
    """Create a six-digit code without committing the transaction."""

    now = datetime.now(timezone.utc)
    code = f"{secrets.randbelow(1_000_000):06d}"

    try:
        existing_codes = db.scalars(
            select(EmailVerification)
            .where(EmailVerification.user_id == user.id)
            .with_for_update()
        ).all()

        for existing_code in existing_codes:
            db.delete(existing_code)

        verification = EmailVerification(
            user_id=user.id,
            code_hash=hash_verification_code(code),
            expires_at=now + timedelta(
                minutes=CODE_EXPIRY_MINUTES
            ),
            attempts=0,
        )

        db.add(verification)
        db.flush()

        # The caller must commit after email delivery succeeds.
        return code

    except Exception:
        db.rollback()
        raise


def verify_email_code(
    db: Session,
    user: User,
    submitted_code: str,
) -> bool:
    """Verify a code, enforce expiry and attempts, and mark the user verified."""

    now = datetime.now(timezone.utc)

    try:
        verification = db.scalar(
            select(EmailVerification)
            .where(EmailVerification.user_id == user.id)
            .order_by(EmailVerification.created_at.desc())
            .with_for_update()
        )

        if verification is None:
            db.rollback()
            return False

        if verification.expires_at <= now:
            db.delete(verification)
            db.commit()
            return False

        if verification.attempts >= MAX_VERIFICATION_ATTEMPTS:
            db.delete(verification)
            db.commit()
            return False

        verification.attempts += 1

        submitted_hash = hash_verification_code(submitted_code)

        if not secrets.compare_digest(
            verification.code_hash,
            submitted_hash,
        ):
            if verification.attempts >= MAX_VERIFICATION_ATTEMPTS:
                db.delete(verification)

            db.commit()
            return False

        user.is_email_verified = True
        db.delete(verification)
        db.commit()

        return True

    except Exception:
        db.rollback()
        raise
