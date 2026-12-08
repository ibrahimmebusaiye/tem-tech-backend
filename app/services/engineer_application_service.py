from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.roles import ADMIN, ENGINEER, MANAGER, STAFF, SUPER_ADMIN
from app.models.engineer_application import (
    EngineerApplication,
    EngineerApplicationEvidence,
    EngineerApplicationReview,
)
from app.models.role import Role, UserRole
from app.models.user import User
from app.schemas.engineer_application import (
    EngineerApplicationCreate,
    EngineerApplicationDecisionCreate,
    EngineerApplicationReviewCreate,
)
from app.services.analytics_service import record_server_event
from app.services.audit_service import record_audit_event
from app.services.notification_service import create_notification, enqueue_email

ACTIVE_APPLICATION_STATUSES = {"pending", "under_review"}
REVIEWER_ROLES = {STAFF, MANAGER, ADMIN, SUPER_ADMIN}
DECISION_ROLES = {ADMIN, SUPER_ADMIN}


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _get_actor_roles(db: Session, actor_id: int) -> set[str]:
    statement = (
        select(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == actor_id)
    )
    return set(db.execute(statement).scalars().all())


def _get_primary_actor_role(db: Session, actor_id: int) -> str | None:
    roles = _get_actor_roles(db, actor_id)

    for role in (SUPER_ADMIN, ADMIN, MANAGER, STAFF):
        if role in roles:
            return role

    return None


def _require_reviewer(db: Session, actor_id: int) -> str:
    role = _get_primary_actor_role(db, actor_id)

    if role not in REVIEWER_ROLES:
        raise PermissionError("You are not allowed to review engineer applications.")

    return role


def _add_review_record(
    db: Session,
    *,
    application_id: int,
    actor_id: int,
    actor_role: str,
    action: str,
    notes: str | None = None,
) -> None:
    db.add(
        EngineerApplicationReview(
            application_id=application_id,
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            notes=notes,
        )
    )


def submit_engineer_application(
    db: Session,
    user: User,
    application_data: EngineerApplicationCreate,
    selfie_path: str,
    business_logo_path: str | None,
    evidence_metadata: list[dict],
) -> EngineerApplication:
    if not user.is_active:
        raise ValueError("Your account is inactive.")

    if not user.is_email_verified:
        raise ValueError("Please verify your email before applying.")

    existing = db.execute(
        select(EngineerApplication.id).where(
            EngineerApplication.user_id == user.id,
            EngineerApplication.status.in_(ACTIVE_APPLICATION_STATUSES),
        )
    ).scalar_one_or_none()

    if existing is not None:
        raise ValueError("You already have an active engineer application.")

    application = EngineerApplication(
        user_id=user.id,
        full_name=application_data.full_name,
        email=str(application_data.email),
        phone=application_data.phone,
        business_name=application_data.business_name,
        business_location=application_data.business_location,
        repair_experience=application_data.repair_experience,
        selfie_path=selfie_path,
        business_logo_path=business_logo_path,
        status="pending",
    )

    db.add(application)

    try:
        db.flush()

        for item in evidence_metadata:
            db.add(
                EngineerApplicationEvidence(
                    application_id=application.id,
                    evidence_type=item["evidence_type"],
                    original_filename=item["original_filename"],
                    storage_path=item["storage_path"],
                    content_type=item["content_type"],
                    file_size_bytes=item["file_size_bytes"],
                )
            )

        record_audit_event(
            db,
            actor_user_id=user.id,
            action="engineer_application.submitted",
            entity_type="engineer_application",
            entity_id=application.id,
            details={"evidence_count": len(evidence_metadata)},
        )
        record_server_event(db, "engineer_application_submitted", "/engineer-application", user_id=user.id)
        db.commit()
        db.refresh(application)
        return application

    except IntegrityError as exc:
        db.rollback()

        if "uq_engineer_applications_one_active_per_user" in str(exc):
            raise ValueError(
                "You already have an active engineer application."
            ) from exc

        raise


def list_engineer_applications_for_review(
    db: Session,
    status_filter: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> list[EngineerApplication]:
    statement = select(EngineerApplication).order_by(
        EngineerApplication.submitted_at.desc(),
        EngineerApplication.id.desc(),
    )

    if status_filter:
        statement = statement.where(EngineerApplication.status == status_filter)

    statement = statement.offset(skip).limit(limit)
    return list(db.execute(statement).scalars().all())


def get_engineer_application_for_review(
    db: Session,
    application_id: int,
) -> EngineerApplication | None:
    return db.get(EngineerApplication, application_id)


def start_engineer_application_review(
    db: Session,
    application_id: int,
    actor: User,
    payload: EngineerApplicationReviewCreate,
) -> EngineerApplication:
    actor_role = _require_reviewer(db, actor.id)
    application = db.get(EngineerApplication, application_id)

    if application is None:
        raise ValueError("Engineer application not found.")

    if application.status != "pending":
        raise ValueError("Only pending applications can be started for review.")

    application.status = "under_review"
    application.updated_at = _utcnow()

    _add_review_record(
        db,
        application_id=application.id,
        actor_id=actor.id,
        actor_role=actor_role,
        action="screening_started",
        notes=payload.notes,
    )
    record_audit_event(
        db,
        actor_user_id=actor.id,
        actor_role=actor_role,
        action="engineer_application.screening_started",
        entity_type="engineer_application",
        entity_id=application.id,
        details={},
    )

    db.commit()
    db.refresh(application)
    return application


def decide_engineer_application(
    db: Session,
    application_id: int,
    actor: User,
    payload: EngineerApplicationDecisionCreate,
) -> EngineerApplication:
    actor_role = _get_primary_actor_role(db, actor.id)

    if actor_role not in DECISION_ROLES:
        raise PermissionError("You are not allowed to approve or reject applications.")

    application = db.get(EngineerApplication, application_id)

    if application is None:
        raise ValueError("Engineer application not found.")

    if application.status != "under_review":
        raise ValueError("Only applications under review can receive a decision.")

    decision = payload.decision.strip().lower()

    if decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be 'approved' or 'rejected'.")

    application.status = decision
    application.decision_by = actor.id
    application.decision_at = _utcnow()
    application.updated_at = _utcnow()

    _add_review_record(
        db,
        application_id=application.id,
        actor_id=actor.id,
        actor_role=actor_role,
        action=decision,
        notes=payload.notes,
    )

    if decision == "approved":
        engineer_role = db.execute(
            select(Role).where(Role.name == ENGINEER)
        ).scalar_one_or_none()

        if engineer_role is None:
            raise ValueError("Engineer role is not configured.")

        assignment = db.execute(
            select(UserRole).where(
                UserRole.user_id == application.user_id,
                UserRole.role_id == engineer_role.id,
            )
        ).scalar_one_or_none()

        if assignment is None:
            db.add(
                UserRole(
                    user_id=application.user_id,
                    role_id=engineer_role.id,
                )
            )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        actor_role=actor_role,
        action=f"engineer_application.{decision}",
        entity_type="engineer_application",
        entity_id=application.id,
        details={"decision": decision},
    )
    applicant = db.get(User, application.user_id)
    if applicant is not None:
        create_notification(db, applicant.id, "engineer_application_decision", "Engineer application updated", f"Your engineer application has been {decision}.", {"application_id": application.id, "status": decision})
        safe_status = decision
        enqueue_email(db, applicant.email, "TEM-TECH engineer application update", f"Your engineer application has been {safe_status}.", f"<p>Your engineer application has been <strong>{safe_status}</strong>.</p>")

    db.commit()
    db.refresh(application)
    return application

def suspend_engineer_application(db: Session, application_id: int, actor: User, reason: str) -> EngineerApplication:
    from app.models.user_session import UserSession
    from app.services.notification_service import create_notification, enqueue_email

    application = db.scalar(
        select(EngineerApplication).where(EngineerApplication.id == application_id).with_for_update()
    )
    if application is None:
        raise LookupError("Engineer application not found.")
    if application.status != "approved":
        raise ValueError("Only an approved engineer application can be suspended.")

    user_id = application.user_id
    approved_applications = db.scalars(
        select(EngineerApplication).where(
            EngineerApplication.user_id == user_id,
            EngineerApplication.status == "approved",
        ).with_for_update()
    ).all()
    now = _utcnow()
    for approved_application in approved_applications:
        approved_application.status = "suspended"
        approved_application.updated_at = now
        _add_review_record(
            db,
            application_id=approved_application.id,
            actor_id=actor.id,
            actor_role=_get_primary_actor_role(db, actor.id),
            action="suspended",
            notes=reason,
        )

    engineer_role = db.scalar(select(Role).where(Role.name == ENGINEER))
    if engineer_role is not None:
        assignment = db.scalar(select(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == engineer_role.id).with_for_update())
        if assignment is not None:
            db.delete(assignment)

    active_sessions = db.scalars(select(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None)).with_for_update()).all()
    for session in active_sessions:
        session.revoked_at = now
        session.refresh_token_hash = None
        session.previous_refresh_token_hash = None

    record_audit_event(db, actor_user_id=actor.id, action="engineer_application.suspended", entity_type="engineer_application", entity_id=application.id, details={"reason": reason, "revoked_sessions": len(active_sessions)})
    applicant = db.get(User, user_id)
    if applicant is not None:
        create_notification(db, applicant.id, "engineer_access_suspended", "Engineer access suspended", "Your engineer purchasing access has been suspended. Contact TEM-TECH support for assistance.", {"application_id": application.id, "status": "suspended"})
        enqueue_email(db, applicant.email, "TEM-TECH engineer access update", "Your engineer purchasing access has been suspended. Please contact TEM-TECH support.", "<p>Your engineer purchasing access has been suspended.</p><p>Please contact TEM-TECH support for assistance.</p>")

    db.commit()
    db.refresh(application)
    return application
