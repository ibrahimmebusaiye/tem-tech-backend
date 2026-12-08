from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.config import settings
from app.core.permissions import CONTACT_MANAGE, CONTACT_VIEW
from app.database.session import get_db
from app.models.user import User
from app.schemas.contact_message import (
    ContactMessageCreate,
    ContactMessageResponse,
    ContactMessageUpdate,
)
from app.services.contact_message_service import (
    create_contact_message,
    list_contact_messages,
    update_contact_message,
)

router = APIRouter(prefix="/contact", tags=["Contact"])

@router.post("", response_model=ContactMessageResponse, status_code=status.HTTP_201_CREATED)
async def submit_contact_message(payload: ContactMessageCreate, request: Request, db: Session = Depends(get_db)):
    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is not None:
        ip = request.client.host if request.client else "unknown"
        try:
            key = f"temtech:contact-rate:{ip}"
            count = await redis_client.incr(key)
            if count == 1:
                await redis_client.expire(key, 600)
            if count > 5:
                raise HTTPException(status_code=429, detail="Too many contact messages. Please try again later.")
        except HTTPException:
            raise
        except Exception as exc:
            if settings.AUTH_RATE_LIMIT_FAIL_CLOSED:
                raise HTTPException(status_code=503, detail="Contact form is temporarily unavailable.") from exc
    return create_contact_message(db, payload)

@router.get("/messages", response_model=list[ContactMessageResponse])
def get_contact_messages(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), status_filter: str | None = Query(None, pattern="^(open|in_progress|resolved|closed)$"), current_user: User = Depends(require_permission(CONTACT_VIEW)), db: Session = Depends(get_db)):
    return list_contact_messages(db, offset, limit, status_filter)

@router.patch("/messages/{message_id}", response_model=ContactMessageResponse)
def update_contact_message_endpoint(message_id: int, payload: ContactMessageUpdate, current_user: User = Depends(require_permission(CONTACT_MANAGE)), db: Session = Depends(get_db)):
    try:
        return update_contact_message(db, message_id, current_user.id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
