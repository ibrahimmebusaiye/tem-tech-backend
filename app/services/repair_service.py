import html
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.repair_request import RepairRequest
from app.services.assignment_service import require_active_operational_user
from app.services.audit_service import record_audit_event
from app.services.notification_service import create_notification, enqueue_email

REPAIR_TRANSITIONS = {
    "submitted": {"reviewing", "cancelled"},
    "reviewing": {"awaiting_device", "in_repair", "cancelled"},
    "awaiting_device": {"in_repair", "cancelled"},
    "in_repair": {"ready_for_collection", "cancelled"},
    "ready_for_collection": {"completed", "in_repair"},
    "completed": set(),
    "cancelled": set(),
}

def create_repair_request(db: Session, user_id: int | None, payload) -> RepairRequest:
    request = RepairRequest(
        reference=f"RPR-{uuid4().hex[:12].upper()}", user_id=user_id,
        full_name=payload.full_name.strip(), email=str(payload.email).lower(),
        phone=payload.phone.strip(), device_type=payload.device_type.strip(),
        device_model=payload.device_model.strip(), issue_description=payload.issue_description.strip(),
        status="submitted",
    )
    db.add(request)
    db.flush()
    record_audit_event(db, actor_user_id=user_id, actor_role=("customer" if user_id else "public"), action="repair.request_created", entity_type="repair_request", entity_id=request.id, details={"reference": request.reference})
    safe_reference = html.escape(request.reference)
    enqueue_email(db, request.email, f"TEM-TECH repair request received — {request.reference}", f"We received your repair request. Reference: {request.reference}.", f"<p>We received your repair request.</p><p>Your reference is <strong>{safe_reference}</strong>.</p>")
    db.commit()
    db.refresh(request)
    return request

def list_own_repairs(db: Session, user_id: int, offset: int = 0, limit: int = 50):
    return db.scalars(select(RepairRequest).where(RepairRequest.user_id == user_id).order_by(RepairRequest.created_at.desc()).offset(offset).limit(limit)).all()

def list_repairs(db: Session, offset: int = 0, limit: int = 50, status_filter: str | None = None):
    statement = select(RepairRequest)
    if status_filter:
        statement = statement.where(RepairRequest.status == status_filter)
    return db.scalars(statement.order_by(RepairRequest.created_at.desc()).offset(offset).limit(limit)).all()

def update_repair_request(db: Session, repair_id: int, actor_user_id: int, payload) -> RepairRequest:
    request = db.scalar(select(RepairRequest).where(RepairRequest.id == repair_id).with_for_update())
    if request is None:
        raise LookupError("Repair request not found.")
    if payload.status not in REPAIR_TRANSITIONS.get(request.status, set()):
        raise ValueError(f"Repair request cannot move from {request.status} to {payload.status}.")
    previous_status = request.status
    request.status = payload.status
    if "assigned_to_id" in payload.model_fields_set:
        if payload.assigned_to_id is not None:
            require_active_operational_user(db, payload.assigned_to_id)
        request.assigned_to_id = payload.assigned_to_id
    if payload.internal_notes is not None:
        request.internal_notes = payload.internal_notes
    if payload.resolution_notes is not None:
        request.resolution_notes = payload.resolution_notes
    if payload.status in {"completed", "cancelled"}:
        request.closed_at = datetime.now(UTC)
    record_audit_event(db, actor_user_id=actor_user_id, action="repair.request_updated", entity_type="repair_request", entity_id=request.id, details={"previous_status": previous_status, "new_status": request.status, "assigned_to_id": request.assigned_to_id})
    status_message = f"Your repair request {request.reference} is now {request.status.replace('_', ' ')}."
    if request.user_id is not None:
        create_notification(db, request.user_id, "repair_status", "Repair request updated", status_message, {"repair_id": request.id, "reference": request.reference, "status": request.status})
    safe_message = html.escape(status_message)
    enqueue_email(db, request.email, f"TEM-TECH repair update — {request.reference}", status_message, f"<p>{safe_message}</p>")
    if request.assigned_to_id is not None:
        create_notification(db, request.assigned_to_id, "repair_assigned", "Repair request assigned", f"Repair request {request.reference} has been assigned to you.", {"repair_id": request.id, "reference": request.reference})
    db.commit()
    db.refresh(request)
    return request
