from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ExpenseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str = Field(min_length=2, max_length=100)
    description: str = Field(min_length=5, max_length=2000)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="NGN", pattern="^NGN$")
    expense_date: date
    reference: str | None = Field(default=None, max_length=100)

class ExpenseVoidRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=10, max_length=500)

class ExpenseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    category: str
    description: str
    amount: Decimal
    currency: str
    expense_date: date
    reference: str | None
    status: str
    created_by_id: int
    voided_by_id: int | None
    void_reason: str | None
    created_at: datetime
    voided_at: datetime | None
