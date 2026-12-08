
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.api.dependencies.permissions import require_permission
from app.core.permissions import (
    ENQUIRY_CREATE,
    ENQUIRY_REPLY,
    ENQUIRY_VIEW,
)
from app.database.session import get_db
from app.models.user import User
from app.schemas.enquiry import (
    EnquiryAssignmentUpdate,
    EnquiryCreate,
    EnquiryDetailResponse,
    EnquiryListResponse,
    EnquiryMessageCreate,
    EnquiryResponse,
    EnquiryStatusUpdate,
)
from app.services.enquiry_service import (
    assign_enquiry,
    create_enquiry,
    get_enquiry_detail,
    list_customer_enquiries,
    list_staff_enquiries,
    reply_to_enquiry,
    update_enquiry_status,
)

router = APIRouter(
    prefix="/enquiries",
    tags=["Customer Enquiries & Support"],
)


@router.post(
    "",
    response_model=EnquiryDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_enquiry(
    payload: EnquiryCreate,
    current_user: User = Depends(
        require_permission(ENQUIRY_CREATE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return create_enquiry(
            db=db,
            customer=current_user,
            subject=payload.subject,
            category=payload.category,
            message=payload.message,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get(
    "/mine",
    response_model=EnquiryListResponse,
)
def get_my_enquiries(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    from app.core.permissions import ENQUIRY_VIEW_OWN
    from app.services.permission_service import user_has_permission

    if not user_has_permission(
        db,
        current_user.id,
        ENQUIRY_VIEW_OWN,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view enquiries.",
        )

    return list_customer_enquiries(
        db,
        customer_id=current_user.id,
        skip=skip,
        limit=limit,
    )


@router.get(
    "",
    response_model=EnquiryListResponse,
)
def get_all_enquiries(
    enquiry_status: str | None = Query(
        default=None,
        alias="status",
        max_length=40,
    ),
    assigned_to_id: int | None = Query(default=None, gt=0),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(
        require_permission(ENQUIRY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    try:
        return list_staff_enquiries(
            db,
            status_filter=enquiry_status,
            assigned_to_id=assigned_to_id,
            skip=skip,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get(
    "/{enquiry_id}",
    response_model=EnquiryDetailResponse,
)
def get_enquiry(
    enquiry_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enquiry = get_enquiry_detail(
        db,
        enquiry_id,
        current_user,
    )

    if enquiry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Enquiry not found.",
        )

    return enquiry


@router.post(
    "/{enquiry_id}/messages",
    response_model=EnquiryDetailResponse,
)
def add_enquiry_reply(
    enquiry_id: int,
    payload: EnquiryMessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return reply_to_enquiry(
            db,
            enquiry_id,
            current_user,
            payload.message,
        )

    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Enquiry not found.",
        ) from exc

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.patch(
    "/{enquiry_id}/status",
    response_model=EnquiryResponse,
)
def change_enquiry_status(
    enquiry_id: int,
    payload: EnquiryStatusUpdate,
    current_user: User = Depends(
        require_permission(ENQUIRY_REPLY)
    ),
    db: Session = Depends(get_db),
):
    try:
        enquiry = update_enquiry_status(
            db,
            enquiry_id,
            payload.status,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if enquiry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Enquiry not found.",
        )

    return enquiry


@router.patch(
    "/{enquiry_id}/assignment",
    response_model=EnquiryResponse,
)
def change_enquiry_assignment(
    enquiry_id: int,
    payload: EnquiryAssignmentUpdate,
    current_user: User = Depends(
        require_permission(ENQUIRY_REPLY)
    ),
    db: Session = Depends(get_db),
):
    try:
        enquiry = assign_enquiry(
            db,
            enquiry_id,
            payload.assigned_to_id,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if enquiry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Enquiry not found.",
        )

    return enquiry
