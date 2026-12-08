import mimetypes
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.api.dependencies.permissions import require_permission
from app.core.permissions import ENGINEER_APPROVE, ENGINEER_REVIEW, ENGINEER_SUSPEND
from app.database.session import get_db
from app.models.engineer_application import (
    EngineerApplicationEvidence,
    EngineerApplicationReview,
)
from app.models.user import User
from app.schemas.engineer_application import (
    EngineerApplicationCreate,
    EngineerApplicationDecisionCreate,
    EngineerApplicationDecisionResponse,
    EngineerApplicationResponse,
    EngineerApplicationReviewCreate,
    EngineerApplicationReviewDetailResponse,
    EngineerApplicationSuspendRequest,
)
from app.services.audit_service import record_audit_event
from app.services.engineer_application_service import (
    decide_engineer_application,
    get_engineer_application_for_review,
    list_engineer_applications_for_review,
    start_engineer_application_review,
    submit_engineer_application,
    suspend_engineer_application,
)
from app.services.private_file_storage import (
    PRIVATE_UPLOAD_ROOT,
    store_evidence_upload,
    store_image_upload,
)

router = APIRouter(
    prefix="/engineer-applications",
    tags=["Engineer Applications"],
)

MAX_EVIDENCE_FILES = 5
VALID_REVIEW_STATUSES = {
    "pending",
    "under_review",
    "approved",
    "rejected",
    "suspended",
}


def delete_private_file(storage_path: str | None) -> None:
    """Delete a stored file safely when submission fails."""
    if not storage_path:
        return

    root = PRIVATE_UPLOAD_ROOT.resolve()
    target = (root / storage_path).resolve()

    if target.is_relative_to(root) and target.is_file():
        target.unlink()


@router.post(
    "",
    response_model=EngineerApplicationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_engineer_application(
    full_name: str = Form(..., min_length=2, max_length=200),
    email: str = Form(...),
    phone: str = Form(..., min_length=7, max_length=30),
    business_name: str = Form(..., min_length=2, max_length=200),
    business_location: str = Form(..., min_length=2, max_length=255),
    repair_experience: str = Form(..., min_length=20, max_length=5000),
    selfie: UploadFile = File(...),
    business_logo: UploadFile | None = File(default=None),
    evidence_files: list[UploadFile] = File(default=[]),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    application_data = EngineerApplicationCreate(
        full_name=full_name,
        email=email,
        phone=phone,
        business_name=business_name,
        business_location=business_location,
        repair_experience=repair_experience,
    )

    if len(evidence_files) > MAX_EVIDENCE_FILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"You can upload up to {MAX_EVIDENCE_FILES} evidence files.",
        )

    selfie_path = None
    business_logo_path = None
    evidence_storage_paths = []
    evidence_metadata = []

    try:
        selfie_path = await store_image_upload(
            selfie,
            subdirectory=f"engineer-applications/{current_user.id}/selfies",
        )

        if business_logo is not None and business_logo.filename:
            business_logo_path = await store_image_upload(
                business_logo,
                subdirectory=f"engineer-applications/{current_user.id}/logos",
            )

        for evidence_file in evidence_files:
            if not evidence_file.filename:
                continue

            stored_file = await store_evidence_upload(
                evidence_file,
                subdirectory=f"engineer-applications/{current_user.id}/evidence",
            )

            evidence_storage_paths.append(stored_file.storage_path)
            evidence_metadata.append(
                {
                    "evidence_type": stored_file.evidence_type,
                    "original_filename": stored_file.original_filename,
                    "storage_path": stored_file.storage_path,
                    "content_type": stored_file.content_type,
                    "file_size_bytes": stored_file.file_size_bytes,
                }
            )

        return submit_engineer_application(
            db=db,
            user=current_user,
            application_data=application_data,
            selfie_path=selfie_path,
            business_logo_path=business_logo_path,
            evidence_metadata=evidence_metadata,
        )

    except ValueError as exc:
        db.rollback()
        delete_private_file(selfie_path)
        delete_private_file(business_logo_path)

        for storage_path in evidence_storage_paths:
            delete_private_file(storage_path)

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except SQLAlchemyError as exc:
        db.rollback()
        delete_private_file(selfie_path)
        delete_private_file(business_logo_path)

        for storage_path in evidence_storage_paths:
            delete_private_file(storage_path)

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to submit the engineer application.",
        ) from exc

    except Exception:
        db.rollback()
        delete_private_file(selfie_path)
        delete_private_file(business_logo_path)

        for storage_path in evidence_storage_paths:
            delete_private_file(storage_path)

        raise


@router.get(
    "/review",
    response_model=list[EngineerApplicationResponse],
)
def list_applications_for_review(
    application_status: str | None = Query(
        default=None,
        alias="status",
    ),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(require_permission(ENGINEER_REVIEW)),
    db: Session = Depends(get_db),
):
    if (
        application_status is not None
        and application_status not in VALID_REVIEW_STATUSES
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid application status filter.",
        )

    return list_engineer_applications_for_review(
        db=db,
        status_filter=application_status,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/review/{application_id}",
    response_model=EngineerApplicationReviewDetailResponse,
)
def get_application_review_detail(
    application_id: int,
    current_user: User = Depends(require_permission(ENGINEER_REVIEW)),
    db: Session = Depends(get_db),
):
    application = get_engineer_application_for_review(
        db=db,
        application_id=application_id,
    )

    if application is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engineer application not found.",
        )

    evidence = (
        db.query(EngineerApplicationEvidence)
        .filter(
            EngineerApplicationEvidence.application_id == application.id
        )
        .order_by(EngineerApplicationEvidence.id.asc())
        .all()
    )

    reviews = (
        db.query(EngineerApplicationReview)
        .filter(
            EngineerApplicationReview.application_id == application.id
        )
        .order_by(EngineerApplicationReview.created_at.asc())
        .all()
    )

    return {
        "id": application.id,
        "user_id": application.user_id,
        "full_name": application.full_name,
        "email": application.email,
        "phone": application.phone,
        "business_name": application.business_name,
        "business_location": application.business_location,
        "repair_experience": application.repair_experience,
        "status": application.status,
        "submitted_at": application.submitted_at,
        "updated_at": application.updated_at,
        "selfie_available": bool(application.selfie_path),
        "business_logo_available": bool(application.business_logo_path),
        "evidence": evidence,
        "reviews": reviews,
    }


@router.post(
    "/review/{application_id}/start",
    response_model=EngineerApplicationResponse,
)
def start_application_review(
    application_id: int,
    payload: EngineerApplicationReviewCreate,
    current_user: User = Depends(require_permission(ENGINEER_REVIEW)),
    db: Session = Depends(get_db),
):
    try:
        return start_engineer_application_review(
            db=db,
            application_id=application_id,
            actor=current_user,
            payload=payload,
        )

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        message = str(exc)
        status_code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in message.lower()
            else status.HTTP_409_CONFLICT
        )
        raise HTTPException(
            status_code=status_code,
            detail=message,
        ) from exc


@router.post(
    "/review/{application_id}/decision",
    response_model=EngineerApplicationDecisionResponse,
)
def decide_application(
    application_id: int,
    payload: EngineerApplicationDecisionCreate,
    current_user: User = Depends(require_permission(ENGINEER_APPROVE)),
    db: Session = Depends(get_db),
):
    try:
        application = decide_engineer_application(
            db=db,
            application_id=application_id,
            actor=current_user,
            payload=payload,
        )

        return {
            "id": application.id,
            "status": application.status,
            "decision_at": application.decision_at,
            "decision_by": application.decision_by,
        }

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        message = str(exc)
        status_code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in message.lower()
            else status.HTTP_409_CONFLICT
        )
        raise HTTPException(
            status_code=status_code,
            detail=message,
        ) from exc


def _private_file_response(db: Session, actor: User, application, storage_path: str, filename: str, media_type: str):
    root = PRIVATE_UPLOAD_ROOT.resolve()
    target = (root / storage_path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Private file not found.")
    record_audit_event(
        db,
        actor_user_id=actor.id,
        action="engineer_application.private_file_downloaded",
        entity_type="engineer_application",
        entity_id=application.id,
        details={"file_name": filename},
    )
    db.commit()
    return FileResponse(
        path=target,
        media_type=media_type,
        filename=filename,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/review/{application_id}/files/selfie")
def download_application_selfie(
    application_id: int,
    current_user: User = Depends(require_permission(ENGINEER_REVIEW)),
    db: Session = Depends(get_db),
):
    application = get_engineer_application_for_review(db, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Engineer application not found.")
    if not application.selfie_path:
        raise HTTPException(status_code=404, detail="Selfie file not found.")
    media_type = mimetypes.guess_type(application.selfie_path)[0] or "application/octet-stream"
    suffix = Path(application.selfie_path).suffix.lower() or ".bin"
    return _private_file_response(db, current_user, application, application.selfie_path, f"engineer-selfie{suffix}", media_type)


@router.get("/review/{application_id}/files/business-logo")
def download_application_business_logo(
    application_id: int,
    current_user: User = Depends(require_permission(ENGINEER_REVIEW)),
    db: Session = Depends(get_db),
):
    application = get_engineer_application_for_review(db, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Engineer application not found.")
    if not application.business_logo_path:
        raise HTTPException(status_code=404, detail="Business logo not found.")
    media_type = mimetypes.guess_type(application.business_logo_path)[0] or "application/octet-stream"
    suffix = Path(application.business_logo_path).suffix.lower() or ".bin"
    return _private_file_response(db, current_user, application, application.business_logo_path, f"engineer-business-logo{suffix}", media_type)


@router.get("/review/{application_id}/files/evidence/{evidence_id}")
def download_application_evidence(
    application_id: int,
    evidence_id: int,
    current_user: User = Depends(require_permission(ENGINEER_REVIEW)),
    db: Session = Depends(get_db),
):
    application = get_engineer_application_for_review(db, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Engineer application not found.")
    evidence = db.query(EngineerApplicationEvidence).filter(
        EngineerApplicationEvidence.id == evidence_id,
        EngineerApplicationEvidence.application_id == application_id,
    ).one_or_none()
    if evidence is None:
        raise HTTPException(status_code=404, detail="Evidence file not found.")
    safe_name = Path(evidence.original_filename.replace("\\", "/")).name[:180] or "engineer-evidence"
    return _private_file_response(db, current_user, application, evidence.storage_path, safe_name, evidence.content_type)


@router.post("/review/{application_id}/suspend", response_model=EngineerApplicationDecisionResponse)
def suspend_engineer(
    application_id: int,
    payload: EngineerApplicationSuspendRequest,
    current_user: User = Depends(require_permission(ENGINEER_SUSPEND)),
    db: Session = Depends(get_db),
):
    try:
        application = suspend_engineer_application(db, application_id, current_user, payload.reason)
        return {"id": application.id, "status": application.status, "decision_at": application.decision_at, "decision_by": application.decision_by}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
