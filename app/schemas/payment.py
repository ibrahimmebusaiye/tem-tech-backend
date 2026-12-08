from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class PaymentInitializeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: str = Field(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")

class PaymentInitializeResponse(BaseModel):
    payment_id: int
    reference: str
    authorization_url: str
    amount: Decimal
    currency: str
    status: str

class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    order_id: int
    provider: str
    provider_reference: str
    amount: Decimal
    currency: str
    status: str
    channel: str | None = None
    verified_at: datetime | None = None
    created_at: datetime

class PaymentVerificationResponse(BaseModel):
    reference: str
    payment_status: str
    order_status: str
    message: str

class PaymentRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=5, max_length=500)
    idempotency_key: str = Field(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")

class PaymentRefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    payment_id: int
    idempotency_key: str
    amount: Decimal
    reason: str
    status: str
    provider_refund_id: str | None
    created_at: datetime
    processed_at: datetime | None
