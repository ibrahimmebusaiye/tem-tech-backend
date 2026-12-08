from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import AUDIT_VIEW
from app.database.session import get_db
from app.models.audit_event import AuditEvent
from app.models.user import User
from app.schemas.audit import AuditEventResponse

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


@router.get("", response_model=list[AuditEventResponse])
def list_audit_events(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    entity_type: str | None = Query(default=None, max_length=80),
    entity_id: str | None = Query(default=None, max_length=80),
    current_user: User = Depends(require_permission(AUDIT_VIEW)),
    db: Session = Depends(get_db),
):
    statement = select(AuditEvent)
    if entity_type:
        statement = statement.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        statement = statement.where(AuditEvent.entity_id == entity_id)

    return list(
        db.scalars(
            statement.order_by(
                AuditEvent.created_at.desc(), AuditEvent.id.desc()
            ).limit(limit).offset(offset)
        ).all()
    )
