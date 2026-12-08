from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import NOTIFICATION_VIEW_OWN
from app.database.session import get_db
from app.models.user import User
from app.schemas.notification import NotificationResponse
from app.services.notification_service import list_notifications, mark_notification_read

router = APIRouter(prefix="/notifications", tags=["Notifications"])

@router.get("/my", response_model=list[NotificationResponse])
def get_my_notifications(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), current_user: User = Depends(require_permission(NOTIFICATION_VIEW_OWN)), db: Session = Depends(get_db)):
    return list_notifications(db, current_user.id, offset, limit)

@router.post("/{notification_id}/read", response_model=NotificationResponse)
def read_notification(notification_id: int, current_user: User = Depends(require_permission(NOTIFICATION_VIEW_OWN)), db: Session = Depends(get_db)):
    item = mark_notification_read(db, notification_id, current_user.id)
    if item is None:
        raise HTTPException(status_code=404, detail="Notification not found.")
    return item
