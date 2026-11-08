
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.roles import (
    ADMIN,
    MANAGER,
    STAFF,
    SUPER_ADMIN,
)
from app.models.engineer_application import (
    EngineerApplication,
    EngineerApplicationEvidence,
    EngineerApplicationReview,
)
from app.models.role import Role, UserRole
from app.models.user import User
from app.schemas.engineer_application import EngineerApplicationCreate


ACTIVE_APPLICATION_STATUSES = ("pending", "under_review")
ACTIVE_APPLICATION_INDEX = (
    "uq_engineer_applications_one_active_per_user"
)


def submit_engineer_application(
    db: Session,
    user: User,
    application_data: EngineerApplicationCreate,
    selfie_path: str,
    business_logo_path: str | None = None,
    evidence_metadata: list[dict] | None = None,
) -> EngineerApplication:
    """Create an engineer application and its evidence records."""

    if not user.is_active:
        raise ValueError("Inactive users cannot apply.")

    if not user.is_email_verified:
        raise ValueError(
            "Email verification is required before applying."
        )

    existing_application = db.scalar(
        select(EngineerApplication).where(
            EngineerApplication.user_id == user.id,
            EngineerApplication.status.in_(
                ACTIVE_APPLICATION_STATUSES
            ),
        )
    )

    if existing_application:
        raise ValueError(
            "You already have an active engineer application."
        )

    application = EngineerApplication(
        user_id=user.id,
        full_name=application_data.full_name.strip(),
        email=str(application_data.email).lower(),
        phone=application_data.phone.strip(),
        business_name=application_data.business_name.strip(),
        business_location=application_data.business_location.strip(),
        repair_experience=application_data.repair_experience.strip(),
        selfie_path=selfie_path,
        business_logo_path=business_logo_path,
        status="pending",
    )

    db.add(application)

    try:
        db.flush()

        for evidence in evidence_metadata or []:
            db.add(
                EngineerApplicationEvidence(
                    application_id=application.id,
                    evidence_type=evidence["evidence_type"],
                    original_filename=evidence["original_filename"],
                    storage_path=evidence["storage_path"],
                    content_type=evidence["content_type"],
                    file_size_bytes=evidence["file_size_bytes"],
                )
            )

        db.commit()

    except IntegrityError as exc:
        db.rollback()

        original_error = getattr(exc, "orig", None)
        diagnostic = getattr(original_error, "diag", None)
        constraint_name = getattr(
            diagnostic, "constraint_name", None
        )

        if constraint_name == ACTIVE_APPLICATION_INDEX:
            raise ValueError(
                "You already have an active engineer application."
            ) from exc

        raise

    db.refresh(application)
    return application


def list_engineer_applications_for_review(
    db: Session,
    status_filter: str | None = None,
) -> list[EngineerApplication]:
    """Return applications for staff review, newest first."""

    query = select(EngineerApplication)

    if status_filter is not None:
        query = query.where(
            EngineerApplication.status == status_filter
        )

    query = query.order_by(
        EngineerApplication.submitted_at.desc(),
        EngineerApplication.id.desc(),
    )

    return list(db.scalars(query).all())


def get_engineer_application_for_review(
    db: Session,
    application_id: int,
) -> EngineerApplication | None:
    """Return one application for staff review."""

    return db.get(EngineerApplication, application_id)


def _get_actor_roles(db: Session, user_id: int) -> set[str]:
    """Return role names assigned to a user."""

    role_names = db.scalars(
        select(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
    ).all()

    return set(role_names)


def start_engineer_application_review(
    db: Session,
    application_id: int,
    reviewer: User,
    notes: str | None = None,
) -> EngineerApplication:
    """Move a pending application into review and record the action."""

    application = db.get(EngineerApplication, application_id)

    if application is None:
        raise LookupError("Engineer application not found.")

    if application.status != "pending":
        raise ValueError(
            "Only pending applications can be moved into review."
        )

    roles = _get_actor_roles(db, reviewer.id)
    actor_role = next(
        (
            role
            for role in (SUPER_ADMIN, ADMIN, MANAGER, STAFF)
            if role in roles
        ),
        "unknown",
    )

    application.status = "under_review"

    db.add(
        EngineerApplicationReview(
            application_id=application.id,
            actor_id=reviewer.id,
            actor_role=actor_role,
            action="screening_started",
            notes=notes.strip() if notes else None,
        )
    )

    db.commit()
    db.refresh(application)

    return application


def decide_engineer_application(
    db: Session,
    application_id: int,
    decision: str,
    decision_maker: User,
    notes: str | None = None,
) -> EngineerApplication:
    """Approve or reject an application and record the decision."""

    normalized_decision = decision.strip().lower()

    if normalized_decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be approved or rejected.")

    application = db.get(EngineerApplication, application_id)

    if application is None:
        raise LookupError("Engineer application not found.")

    if application.status not in ACTIVE_APPLICATION_STATUSES:
        raise ValueError(
            "Only pending or under-review applications can be decided."
        )

    roles = _get_actor_roles(db, decision_maker.id)
    actor_role = next(
        (
            role
            for role in (SUPER_ADMIN, ADMIN, MANAGER)
            if role in roles
        ),
        "unknown",
    )

    application.status = normalized_decision
    application.decision_by = decision_maker.id
    application.decision_at = datetime.now(timezone.utc)

    db.add(
        EngineerApplicationReview(
            application_id=application.id,
                actor_id=decision_maker.id,
                actor_role=actor_role,
                action=normalized_decision,
                notes=notes.strip() if notes else None,
        )
    )

    db.commit()
    db.refresh(application)

    return application