from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import FINANCE_VIEW, REPORTS_VIEW
from app.database.session import get_db
from app.models.user import User
from app.schemas.report import (
    FinanceReportResponse,
    InventoryReportResponse,
    OrderReportResponse,
)
from app.services.reporting_service import (
    get_finance_report,
    get_inventory_report,
    get_order_report,
)

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("/orders", response_model=OrderReportResponse)
def get_orders_report(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    current_user: User = Depends(require_permission(REPORTS_VIEW)),
    db: Session = Depends(get_db),
):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_from cannot be later than date_to.",
        )

    return get_order_report(
        db,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/inventory", response_model=InventoryReportResponse)
def get_inventory_report_endpoint(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(require_permission(REPORTS_VIEW)),
    db: Session = Depends(get_db),
):
    return get_inventory_report(db, offset=offset, limit=limit)


@router.get("/finance", response_model=FinanceReportResponse)
def get_finance_report_endpoint(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    current_user: User = Depends(require_permission(FINANCE_VIEW)),
    db: Session = Depends(get_db),
):
    period_end = date_to or datetime.now(UTC)
    period_start = date_from or (period_end - timedelta(days=30))
    if period_start.tzinfo is None:
        period_start = period_start.replace(tzinfo=UTC)
    if period_end.tzinfo is None:
        period_end = period_end.replace(tzinfo=UTC)
    if period_start > period_end:
        raise HTTPException(status_code=400, detail="date_from cannot be later than date_to.")
    if (period_end - period_start).days > 1095:
        raise HTTPException(status_code=422, detail="Finance report range cannot exceed three years.")
    return get_finance_report(db, date_from=period_start, date_to=period_end)