from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import (
    STAFF_VIEW,
    PRIVILEGED_ACCOUNT_MANAGE,
)
from app.database.session import get_db
from app.models.user import User
from app.schemas.staff import (
    StaffActivationRequest,
    StaffActivationResponse,
    StaffCreate,
    StaffResponse,
    StaffUpdate,
)
from app.services.email_delivery_service import EmailDeliveryError
from app.services.staff_service import (
    activate_staff_invitation,
    create_staff,
    get_staff,
    list_staff,
    update_staff,
)


router = APIRouter(prefix="/staff", tags=["Staff Management"])


@router.get("", response_model=list[StaffResponse])
def get_staff_list(
    current_user: User = Depends(require_permission(STAFF_VIEW)),
    db: Session = Depends(get_db),
):
    return list_staff(db)


@router.get("/{user_id}", response_model=StaffResponse)
def get_staff_member(
    user_id: int,
    current_user: User = Depends(require_permission(STAFF_VIEW)),
    db: Session = Depends(get_db),
):
    staff_member = get_staff(db, user_id)

    if staff_member is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Staff member not found.",
        )

    return staff_member


@router.post(
    "",
    response_model=StaffResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_staff_member(
    payload: StaffCreate,
    current_user: User = Depends(
        require_permission(PRIVILEGED_ACCOUNT_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return create_staff(
            db,
            payload,
            invited_by_user_id=current_user.id,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to deliver the staff invitation email.",
        ) from exc


@router.post(
    "/activate",
    response_model=StaffActivationResponse,
)
def activate_staff_account(
    payload: StaffActivationRequest,
    db: Session = Depends(get_db),
):
    try:
        activated = activate_staff_invitation(
            db,
            token=payload.token,
            password=payload.password,
        )

    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to activate the staff account.",
        ) from exc

    if not activated:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The invitation is invalid, expired, or already used.",
        )

    return StaffActivationResponse(
        message="Your staff account has been activated successfully."
    )


@router.patch("/{user_id}", response_model=StaffResponse)
def update_staff_member(
    user_id: int,
    payload: StaffUpdate,
    current_user: User = Depends(
        require_permission(PRIVILEGED_ACCOUNT_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        staff_member = update_staff(
            db,
            user_id,
            payload,
            acting_user_id=current_user.id,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if staff_member is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Staff member not found.",
        )

    return staff_member