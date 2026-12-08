import html
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.contact_message import ContactMessage
from app.services.assignment_service import require_active_operational_user
from app.services.audit_service import record_audit_event
from app.services.notification_service import create_notification, enqueue_email


def create_contact_message(db: Session, payload) -> ContactMessage:
    item = ContactMessage(reference=f"CNT-{uuid4().hex[:12].upper()}", name=payload.name.strip(), email=str(payload.email).lower(), phone=payload.phone.strip() if payload.phone else None, subject=payload.subject.strip(), message=payload.message.strip(), status="open")
    db.add(item)
    db.flush()
    record_audit_event(db, actor_user_id=None, actor_role="public", action="contact_message.created", entity_type="contact_message", entity_id=item.id, details={"reference": item.reference})
    if settings.SUPPORT_EMAIL:
        enqueue_email(db, settings.SUPPORT_EMAIL, f"New TEM-TECH contact message — {item.reference}", f"From: {item.name} ({item.email})\nSubject: {item.subject}\n\n{item.message}", f"<p>From: {html.escape(item.name)} ({html.escape(item.email)})</p><p>Subject: {html.escape(item.subject)}</p><p>{html.escape(item.message).replace(chr(10), '<br>')}</p>")
    db.commit()
    db.refresh(item)
    return item

def list_contact_messages(db: Session, offset: int = 0, limit: int = 50, status_filter: str | None = None):
    statement = select(ContactMessage)
    if status_filter:
        statement = statement.where(ContactMessage.status == status_filter)
    return db.scalars(statement.order_by(ContactMessage.created_at.desc(), ContactMessage.id.desc()).offset(offset).limit(limit)).all()

def update_contact_message(db: Session, message_id: int, actor_user_id: int, payload) -> ContactMessage:
    item = db.scalar(select(ContactMessage).where(ContactMessage.id == message_id).with_for_update())
    if item is None:
        raise LookupError("Contact message not found.")
    previous_status = item.status
    item.status = payload.status
    if "assigned_to_id" in payload.model_fields_set:
        if payload.assigned_to_id is not None:
            require_active_operational_user(db, payload.assigned_to_id)
        item.assigned_to_id = payload.assigned_to_id
    if payload.internal_notes is not None:
        item.internal_notes = payload.internal_notes
    item.updated_at = datetime.now(UTC)
    record_audit_event(db, actor_user_id=actor_user_id, action="contact_message.updated", entity_type="contact_message", entity_id=item.id, details={"previous_status": previous_status, "new_status": item.status, "assigned_to_id": item.assigned_to_id})
    if item.assigned_to_id is not None:
        create_notification(db, item.assigned_to_id, "contact_message_assigned", "Contact message assigned", f"Contact message {item.reference} has been assigned to you.", {"contact_message_id": item.id, "reference": item.reference})
    if item.status != previous_status:
        safe_reference = html.escape(item.reference)
        enqueue_email(db, item.email, f"TEM-TECH contact message update — {item.reference}", f"Your contact message {item.reference} is now {item.status.replace('_', ' ')}.", f"<p>Your contact message <strong>{safe_reference}</strong> is now {html.escape(item.status.replace('_', ' '))}.</p>")
    db.commit()
    db.refresh(item)
    return item
