from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import SYSTEM_SETTINGS_MANAGE, SYSTEM_SETTINGS_VIEW
from app.database.session import get_db
from app.models.user import User
from app.schemas.system_setting import (
    InventoryReservationSettingResponse,
    InventoryReservationSettingUpdate,
)
from app.services.inventory_reservation_service import (
    get_reservation_duration_minutes,
    update_reservation_duration_minutes,
)

router = APIRouter(prefix="/system-settings", tags=["System Settings"])


@router.get(
    "/inventory-reservation",
    response_model=InventoryReservationSettingResponse,
)
def read_inventory_reservation_setting(
    current_user: User = Depends(require_permission(SYSTEM_SETTINGS_VIEW)),
    db: Session = Depends(get_db),
):
    try:
        minutes = get_reservation_duration_minutes(db)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Inventory reservation setting is not configured.",
        ) from exc
    return InventoryReservationSettingResponse(minutes=minutes)


@router.patch(
    "/inventory-reservation",
    response_model=InventoryReservationSettingResponse,
)
def change_inventory_reservation_setting(
    payload: InventoryReservationSettingUpdate,
    current_user: User = Depends(require_permission(SYSTEM_SETTINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    try:
        minutes = update_reservation_duration_minutes(
            db,
            payload.minutes,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Inventory reservation setting is not configured.",
        ) from exc

    return InventoryReservationSettingResponse(minutes=minutes)
