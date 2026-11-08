from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import REPORTS_VIEW, FINANCE_VIEW
from app.database.session import get_db
from app.models.user import User
from app.schemas.report import (
    OrderReportResponse,
    InventoryReportResponse,
    FinanceReportResponse,
)
from app.services.reporting_service import (
    get_order_report,
    get_inventory_report,
    get_finance_report,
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
    current_user: User = Depends(require_permission(REPORTS_VIEW)),
    db: Session = Depends(get_db),
):
    return get_inventory_report(db)


@router.get("/finance", response_model=FinanceReportResponse)
def get_finance_report_endpoint(
    current_user: User = Depends(require_permission(FINANCE_VIEW)),
    db: Session = Depends(get_db),
):
    return get_finance_report(db)