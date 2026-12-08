
import html
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.permissions import (
    ENQUIRY_REPLY,
    ENQUIRY_REPLY_OWN,
    ENQUIRY_VIEW,
    ENQUIRY_VIEW_OWN,
)
from app.models.enquiry import Enquiry, EnquiryMessage
from app.models.user import User
from app.services.audit_service import record_audit_event
from app.services.notification_service import create_notification, enqueue_email
from app.services.permission_service import user_has_permission

ENQUIRY_STATUSES = {
    "open",
    "in_progress",
    "waiting_for_customer",
    "resolved",
    "closed",
}


def _has_permission(
    db: Session,
    user_id: int,
    permission: str,
) -> bool:
    return user_has_permission(db, user_id, permission)


def _get_enquiry_detail_data(
    db: Session,
    enquiry: Enquiry,
) -> dict:
    messages = db.scalars(
        select(EnquiryMessage)
        .where(EnquiryMessage.enquiry_id == enquiry.id)
        .order_by(
            EnquiryMessage.created_at.asc(),
            EnquiryMessage.id.asc(),
        )
        .limit(200)
    ).all()

    return {
        "id": enquiry.id,
        "customer_id": enquiry.customer_id,
        "assigned_to_id": enquiry.assigned_to_id,
        "subject": enquiry.subject,
        "category": enquiry.category,
        "status": enquiry.status,
        "created_at": enquiry.created_at,
        "updated_at": enquiry.updated_at,
        "messages": messages,
    }


def create_enquiry(
    db: Session,
    customer: User,
    subject: str,
    category: str,
    message: str,
) -> dict:
    subject = subject.strip()
    category = category.strip()
    message = message.strip()

    if not subject or not category or not message:
        raise ValueError("Subject, category and message are required.")

    enquiry = Enquiry(
        customer_id=customer.id,
        subject=subject,
        category=category,
        status="open",
    )

    try:
        db.add(enquiry)
        db.flush()

        first_message = EnquiryMessage(
            enquiry_id=enquiry.id,
            sender_id=customer.id,
            sender_type="customer",
            message=message,
        )

        db.add(first_message)
        record_audit_event(
            db,
            actor_user_id=customer.id,
            action="enquiry.created",
            entity_type="enquiry",
            entity_id=enquiry.id,
            details={"category": category},
        )
        db.commit()
        db.refresh(enquiry)

        return _get_enquiry_detail_data(db, enquiry)

    except Exception:
        db.rollback()
        raise


def list_customer_enquiries(
    db: Session,
    customer_id: int,
    skip: int = 0,
    limit: int = 50,
) -> dict:
    filters = Enquiry.customer_id == customer_id

    total = db.scalar(
        select(func.count())
        .select_from(Enquiry)
        .where(filters)
    ) or 0

    enquiries = db.scalars(
        select(Enquiry)
        .where(filters)
        .order_by(Enquiry.created_at.desc(), Enquiry.id.desc())
        .offset(skip)
        .limit(limit)
    ).all()

    return {
        "items": enquiries,
        "total": total,
    }


def list_staff_enquiries(
    db: Session,
    status_filter: str | None = None,
    assigned_to_id: int | None = None,
    skip: int = 0,
    limit: int = 50,
) -> dict:
    filters = []

    if status_filter is not None:
        if status_filter not in ENQUIRY_STATUSES:
            raise ValueError("Invalid enquiry status.")

        filters.append(Enquiry.status == status_filter)

    if assigned_to_id is not None:
        filters.append(Enquiry.assigned_to_id == assigned_to_id)

    total_query = (
        select(func.count())
        .select_from(Enquiry)
        .where(*filters)
    )

    total = db.scalar(total_query) or 0

    enquiries = db.scalars(
        select(Enquiry)
        .where(*filters)
        .order_by(Enquiry.created_at.desc(), Enquiry.id.desc())
        .offset(skip)
        .limit(limit)
    ).all()

    return {
        "items": enquiries,
        "total": total,
    }


def get_enquiry_detail(
    db: Session,
    enquiry_id: int,
    current_user: User,
) -> dict | None:
    enquiry = db.get(Enquiry, enquiry_id)

    if enquiry is None:
        return None

    is_owner = enquiry.customer_id == current_user.id

    if is_owner:
        allowed = _has_permission(
            db,
            current_user.id,
            ENQUIRY_VIEW_OWN,
        )
    else:
        allowed = _has_permission(
            db,
            current_user.id,
            ENQUIRY_VIEW,
        )

    if not allowed:
        return None

    return _get_enquiry_detail_data(db, enquiry)


def reply_to_enquiry(
    db: Session,
    enquiry_id: int,
    current_user: User,
    message: str,
) -> dict:
    message = message.strip()

    if not message:
        raise ValueError("Message cannot be empty.")

    try:
        enquiry = db.scalar(
            select(Enquiry)
            .where(Enquiry.id == enquiry_id)
            .with_for_update()
        )

        if enquiry is None:
            raise LookupError("Enquiry not found.")

        if enquiry.status == "closed":
            raise ValueError(
                "Closed enquiries cannot receive new replies."
            )

        is_owner = enquiry.customer_id == current_user.id

        if is_owner and _has_permission(
            db,
            current_user.id,
            ENQUIRY_REPLY_OWN,
        ):
            sender_type = "customer"

            if enquiry.status in {
                "waiting_for_customer",
                "resolved",
            }:
                enquiry.status = "in_progress"

        elif _has_permission(
            db,
            current_user.id,
            ENQUIRY_REPLY,
        ):
            sender_type = "staff"
            enquiry.status = "waiting_for_customer"

        else:
            raise PermissionError(
                "You do not have permission to reply to this enquiry."
            )

        enquiry.updated_at = datetime.now(UTC)

        reply = EnquiryMessage(
            enquiry_id=enquiry.id,
            sender_id=current_user.id,
            sender_type=sender_type,
            message=message,
        )

        db.add(reply)

        record_audit_event(
            db,
            actor_user_id=current_user.id,
            action=f"enquiry.{sender_type}_replied",
            entity_type="enquiry",
            entity_id=enquiry.id,
            details={"sender_type": sender_type},
        )

        if sender_type == "staff":
            customer = db.get(User, enquiry.customer_id)

            if customer is not None:
                enquiry_reference = f"Enquiry #{enquiry.id}"
                safe_reference = html.escape(enquiry_reference)

                create_notification(
                    db,
                    customer.id,
                    "enquiry_reply",
                    "New support reply",
                    f"TEM-TECH replied to your enquiry {enquiry_reference}.",
                    {"enquiry_id": enquiry.id},
                )

                enqueue_email(
                    db,
                    customer.email,
                    f"TEM-TECH support reply — {enquiry_reference}",
                    (
                        f"TEM-TECH replied to your enquiry "
                        f"{enquiry_reference}. Sign in to view the reply."
                    ),
                    (
                        f"<p>TEM-TECH replied to your enquiry "
                        f"<strong>{safe_reference}</strong>.</p>"
                        "<p>Sign in to your account to view the reply.</p>"
                    ),
                )

        elif enquiry.assigned_to_id is not None:
            create_notification(
                db,
                enquiry.assigned_to_id,
                "enquiry_customer_reply",
                "Customer replied",
                f"A customer replied to enquiry #{enquiry.id}.",
                {"enquiry_id": enquiry.id},
            )

        db.commit()
        db.refresh(enquiry)

        return _get_enquiry_detail_data(db, enquiry)

    except Exception:
        db.rollback()
        raise


def update_enquiry_status(
    db: Session,
    enquiry_id: int,
    new_status: str,
    actor_user_id: int | None = None,
) -> Enquiry | None:
    if new_status not in ENQUIRY_STATUSES:
        raise ValueError("Invalid enquiry status.")

    try:
        enquiry = db.scalar(
            select(Enquiry)
            .where(Enquiry.id == enquiry_id)
            .with_for_update()
        )

        if enquiry is None:
            return None

        previous_status = enquiry.status
        enquiry.status = new_status
        enquiry.updated_at = datetime.now(UTC)

        if actor_user_id is not None:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                action="enquiry.status_changed",
                entity_type="enquiry",
                entity_id=enquiry.id,
                details={
                    "previous_status": previous_status,
                    "new_status": new_status,
                },
            )

            customer = db.get(User, enquiry.customer_id)

            if customer is not None:
                create_notification(
                    db,
                    customer.id,
                    "enquiry_status",
                    "Support enquiry updated",
                    (
                        f"Your enquiry #{enquiry.id} is now "
                        f"{new_status.replace('_', ' ')}."
                    ),
                    {
                        "enquiry_id": enquiry.id,
                        "status": new_status,
                    },
                )

        db.commit()
        db.refresh(enquiry)

        return enquiry

    except Exception:
        db.rollback()
        raise


def assign_enquiry(
    db: Session,
    enquiry_id: int,
    assigned_to_id: int | None,
    actor_user_id: int | None = None,
) -> Enquiry | None:
    try:
        enquiry = db.scalar(
            select(Enquiry)
            .where(Enquiry.id == enquiry_id)
            .with_for_update()
        )

        if enquiry is None:
            return None

        if assigned_to_id is not None:
            assignee = db.get(User, assigned_to_id)

            if (
                assignee is None
                or not assignee.is_active
                or not assignee.is_email_verified
            ):
                raise ValueError(
                    "The selected staff account is unavailable."
                )

            can_view = _has_permission(
                db,
                assignee.id,
                ENQUIRY_VIEW,
            )

            can_reply = _has_permission(
                db,
                assignee.id,
                ENQUIRY_REPLY,
            )

            if not can_view or not can_reply:
                raise ValueError(
                    "The selected account is not authorized "
                    "to handle enquiries."
                )

        previous_assignee = enquiry.assigned_to_id
        enquiry.assigned_to_id = assigned_to_id
        enquiry.updated_at = datetime.now(UTC)

        if actor_user_id is not None:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                action="enquiry.assigned",
                entity_type="enquiry",
                entity_id=enquiry.id,
                details={
                    "previous_assignee_id": previous_assignee,
                    "assigned_to_id": assigned_to_id,
                },
            )

            if assigned_to_id is not None:
                create_notification(
                    db,
                    assigned_to_id,
                    "enquiry_assigned",
                    "Enquiry assigned to you",
                    f"Enquiry #{enquiry.id} has been assigned to you.",
                    {"enquiry_id": enquiry.id},
                )

        db.commit()
        db.refresh(enquiry)

        return enquiry

    except Exception:
        db.rollback()
        raise
