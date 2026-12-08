from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import ANALYTICS_VIEW
from app.database.session import get_db
from app.models.user import User
from app.schemas.analytics import (
    AnalyticsEventBatch,
    AnalyticsEventIngest,
    AnalyticsOverview,
    AnalyticsReportResponse,
)
from app.services.analytics_service import (
    get_analytics_overview,
    get_analytics_report,
    ingest_public_event,
    ingest_public_events,
)

router = APIRouter(prefix="/analytics", tags=["Analytics"])

@router.post("/events", status_code=202)
async def ingest_event(payload: AnalyticsEventIngest, request: Request, db: Session = Depends(get_db)):
    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is not None:
        ip = request.client.host if request.client else "unknown"
        key = f"temtech:analytics-rate:{ip}"
        try:
            count = await redis_client.incr(key)
            if count == 1:
                await redis_client.expire(key, 60)
            if count > 120:
                raise HTTPException(status_code=429, detail="Analytics event limit exceeded.")
        except HTTPException:
            raise
        except Exception as exc:
            if request.app.state and getattr(request.app.state, "redis", None) is not None:
                raise HTTPException(status_code=503, detail="Analytics ingestion is temporarily unavailable.") from exc
    try:
        created = ingest_public_event(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"accepted": True, "duplicate": not created}

@router.get("/overview", response_model=AnalyticsOverview)
def analytics_overview(days: int = Query(default=30, ge=1, le=365), current_user: User = Depends(require_permission(ANALYTICS_VIEW)), db: Session = Depends(get_db)):
    return get_analytics_overview(db, days)


@router.post("/events/batch", status_code=202)
async def ingest_event_batch(payload: AnalyticsEventBatch, request: Request, db: Session = Depends(get_db)):
    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is not None:
        ip = request.client.host if request.client else "unknown"
        try:
            key = f"temtech:analytics-batch-rate:{ip}"
            count = await redis_client.incr(key)
            if count == 1:
                await redis_client.expire(key, 60)
            if count > 60:
                raise HTTPException(status_code=429, detail="Analytics batch limit exceeded.")
        except HTTPException:
            raise
        except Exception as exc:
            if request.app.state and getattr(request.app.state, "redis", None) is not None:
                raise HTTPException(status_code=503, detail="Analytics ingestion is temporarily unavailable.") from exc
    try:
        return ingest_public_events(db, payload.events)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/reports", response_model=AnalyticsReportResponse)
def analytics_report(start_date: date, end_date: date, group_by: str = Query(default="day", pattern="^(day|week|month)$"), current_user: User = Depends(require_permission(ANALYTICS_VIEW)), db: Session = Depends(get_db)):
    if end_date < start_date or (end_date - start_date).days > 730:
        raise HTTPException(status_code=422, detail="Date range must be valid and no longer than 731 days.")
    return get_analytics_report(db, start_date, end_date, group_by)
