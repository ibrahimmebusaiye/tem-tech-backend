from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.config import settings
from app.core.permissions import (
    REPAIR_MANAGE,
    REPAIR_REQUEST,
    REPAIR_VIEW,
    REPAIR_VIEW_OWN,
)
from app.database.session import get_db
from app.models.user import User
from app.schemas.repair import (
    RepairRequestCreate,
    RepairRequestManagementResponse,
    RepairRequestResponse,
    RepairRequestUpdate,
)
from app.services.repair_service import (
    create_repair_request,
    list_own_repairs,
    list_repairs,
    update_repair_request,
)

router = APIRouter(prefix="/repairs", tags=["Repair Services"])

@router.post("", response_model=RepairRequestResponse, status_code=status.HTTP_201_CREATED)
def submit_repair(payload: RepairRequestCreate, current_user: User = Depends(require_permission(REPAIR_REQUEST)), db: Session = Depends(get_db)):
    return create_repair_request(db, current_user.id, payload)


@router.post("/public", response_model=RepairRequestResponse, status_code=status.HTTP_201_CREATED)
async def submit_public_repair(payload: RepairRequestCreate, request: Request, db: Session = Depends(get_db)):
    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is not None:
        ip = request.client.host if request.client else "unknown"
        try:
            key = f"temtech:repair-rate:{ip}"
            count = await redis_client.incr(key)
            if count == 1:
                await redis_client.expire(key, 3600)
            if count > 3:
                raise HTTPException(status_code=429, detail="Too many repair requests. Please try again later.")
        except HTTPException:
            raise
        except Exception as exc:
            if settings.AUTH_RATE_LIMIT_FAIL_CLOSED:
                raise HTTPException(status_code=503, detail="Repair request form is temporarily unavailable.") from exc
    return create_repair_request(db, None, payload)

@router.get("/my", response_model=list[RepairRequestResponse])
def my_repairs(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), current_user: User = Depends(require_permission(REPAIR_VIEW_OWN)), db: Session = Depends(get_db)):
    return list_own_repairs(db, current_user.id, offset, limit)

@router.get("", response_model=list[RepairRequestManagementResponse])
def manage_repairs(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), status_filter: str | None = Query(None, max_length=30), current_user: User = Depends(require_permission(REPAIR_VIEW)), db: Session = Depends(get_db)):
    return list_repairs(db, offset, limit, status_filter)

@router.patch("/{repair_id}", response_model=RepairRequestManagementResponse)
def manage_repair(repair_id: int, payload: RepairRequestUpdate, current_user: User = Depends(require_permission(REPAIR_MANAGE)), db: Session = Depends(get_db)):
    try:
        return update_repair_request(db, repair_id, current_user.id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
