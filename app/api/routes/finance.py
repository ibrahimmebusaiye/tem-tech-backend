from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import FINANCE_MANAGE, FINANCE_VIEW
from app.database.session import get_db
from app.models.user import User
from app.schemas.expense import ExpenseCreate, ExpenseResponse, ExpenseVoidRequest
from app.services.expense_service import create_expense, list_expenses, void_expense

router = APIRouter(prefix="/finance", tags=["Finance"])

@router.get("/expenses", response_model=list[ExpenseResponse])
def get_expenses(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), status_filter: str | None = Query(None, pattern="^(recorded|voided)$"), current_user: User = Depends(require_permission(FINANCE_VIEW)), db: Session = Depends(get_db)):
    return list_expenses(db, offset, limit, status_filter)

@router.post("/expenses", response_model=ExpenseResponse, status_code=status.HTTP_201_CREATED)
def add_expense(payload: ExpenseCreate, current_user: User = Depends(require_permission(FINANCE_MANAGE)), db: Session = Depends(get_db)):
    return create_expense(db, payload, current_user.id)

@router.post("/expenses/{expense_id}/void", response_model=ExpenseResponse)
def void_expense_endpoint(expense_id: int, payload: ExpenseVoidRequest, current_user: User = Depends(require_permission(FINANCE_MANAGE)), db: Session = Depends(get_db)):
    try:
        return void_expense(db, expense_id, current_user.id, payload.reason)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
