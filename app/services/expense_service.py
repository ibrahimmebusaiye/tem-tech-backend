from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.expense import Expense
from app.services.audit_service import record_audit_event


def create_expense(db: Session, payload, actor_user_id: int) -> Expense:
    item = Expense(category=payload.category.strip(), description=payload.description.strip(), amount=payload.amount, currency=payload.currency, expense_date=payload.expense_date, reference=payload.reference, created_by_id=actor_user_id, status="recorded")
    db.add(item)
    db.flush()
    record_audit_event(db, actor_user_id=actor_user_id, action="finance.expense_recorded", entity_type="expense", entity_id=item.id, details={"category": item.category, "amount": str(item.amount), "currency": item.currency})
    db.commit()
    db.refresh(item)
    return item

def list_expenses(db: Session, offset: int = 0, limit: int = 50, status_filter: str | None = None):
    statement = select(Expense)
    if status_filter:
        statement = statement.where(Expense.status == status_filter)
    return db.scalars(statement.order_by(Expense.expense_date.desc(), Expense.id.desc()).offset(offset).limit(limit)).all()

def void_expense(db: Session, expense_id: int, actor_user_id: int, reason: str) -> Expense:
    item = db.scalar(select(Expense).where(Expense.id == expense_id).with_for_update())
    if item is None:
        raise LookupError("Expense not found.")
    if item.status == "voided":
        raise ValueError("Expense has already been voided.")
    item.status = "voided"
    item.voided_by_id = actor_user_id
    item.voided_at = datetime.now(UTC)
    item.void_reason = reason.strip()
    record_audit_event(db, actor_user_id=actor_user_id, action="finance.expense_voided", entity_type="expense", entity_id=item.id, details={"reason": item.void_reason, "amount": str(item.amount)})
    db.commit()
    db.refresh(item)
    return item
