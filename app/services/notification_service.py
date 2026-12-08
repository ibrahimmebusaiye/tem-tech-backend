import logging
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.notification import EmailOutbox, Notification

logger = logging.getLogger(__name__)

def create_notification(db: Session, user_id: int, notification_type: str, title: str, message: str, data: dict | None = None) -> Notification:
    item = Notification(user_id=user_id, notification_type=notification_type[:60], title=title[:180], message=message[:5000], data=data or {})
    db.add(item)
    db.flush()
    return item

def enqueue_email(db: Session, recipient: str, subject: str, text_body: str, html_body: str) -> EmailOutbox:
    item = EmailOutbox(recipient=recipient, subject=subject[:255], text_body=text_body, html_body=html_body, status="pending", next_attempt_at=datetime.now(UTC))
    db.add(item)
    db.flush()
    return item

def list_notifications(db: Session, user_id: int, offset: int = 0, limit: int = 50):
    return db.scalars(select(Notification).where(Notification.user_id == user_id).order_by(Notification.created_at.desc(), Notification.id.desc()).offset(offset).limit(limit)).all()

def mark_notification_read(db: Session, notification_id: int, user_id: int) -> Notification | None:
    item = db.scalar(select(Notification).where(Notification.id == notification_id, Notification.user_id == user_id).with_for_update())
    if item is None:
        return None
    if item.read_at is None:
        item.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(item)
    return item

def send_email_outbox_batch(db: Session, limit: int = 20) -> int:
    if not settings.RESEND_API_KEY:
        raise RuntimeError("RESEND_API_KEY is not configured.")
    now = datetime.now(UTC)
    due = (
        ((EmailOutbox.status == "pending") & (EmailOutbox.next_attempt_at.is_(None) | (EmailOutbox.next_attempt_at <= now)))
        | ((EmailOutbox.status == "failed") & (EmailOutbox.next_attempt_at <= now))
        | ((EmailOutbox.status == "sending") & (EmailOutbox.next_attempt_at <= now))
    )
    items = db.scalars(select(EmailOutbox).where(due).order_by(EmailOutbox.id).limit(limit).with_for_update(skip_locked=True)).all()
    item_ids = [item.id for item in items]
    lease_until = now + timedelta(minutes=10)
    for item in items:
        item.status = "sending"
        item.attempts += 1
        item.next_attempt_at = lease_until
    db.commit()  # Claim all selected outbox rows atomically.

    sent = 0
    for item_id in item_ids:
        item = db.get(EmailOutbox, item_id)
        if item is None:
            continue
        try:
            with httpx.Client(timeout=15) as client:
                response = client.post("https://api.resend.com/emails", headers={"Authorization": f"Bearer {settings.RESEND_API_KEY.get_secret_value()}", "Content-Type": "application/json"}, json={"from": settings.EMAIL_FROM, "to": [item.recipient], "subject": item.subject, "html": item.html_body, "text": item.text_body})
            response.raise_for_status()
            item.status = "sent"
            item.sent_at = datetime.now(UTC)
            item.next_attempt_at = None
            item.last_error = None
            sent += 1
        except Exception as exc:
            item.last_error = str(exc)[:1000]
            if item.attempts >= 8:
                item.status = "dead_letter"
                item.next_attempt_at = None
            else:
                item.status = "failed"
                item.next_attempt_at = datetime.now(UTC) + timedelta(seconds=min(3600, 2 ** item.attempts * 15))
            logger.exception("Email outbox delivery failed for item %s", item_id)
        db.commit()
    return sent
