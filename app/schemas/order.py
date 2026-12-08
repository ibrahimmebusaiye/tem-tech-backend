
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class OrderItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=1000)


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_quote_id: int = Field(gt=0)
    items: list[OrderItemCreate] = Field(min_length=1, max_length=50)
    idempotency_key: str | None = Field(default=None, min_length=16, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: str
    sku: str
    quantity: int
    unit_price: Decimal


class OrderDeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    delivery_quote_id: int | None
    delivery_method: str
    pricing_method: str
    status: str

    dispatch_location_name: str
    dispatch_address_line: str
    dispatch_city: str
    dispatch_state: str

    pickup_point_name: str | None
    pickup_point_address: str | None
    pickup_point_city: str | None
    pickup_point_state: str | None

    recipient_name: str
    recipient_phone: str
    address_line: str
    area: str | None
    city: str
    lga: str | None
    state: str
    country: str
    delivery_instructions: str | None

    delivery_fee: Decimal
    currency: str
    tracking_reference: str | None


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_number: str
    customer_id: int
    status: str
    payment_status: str

    total_amount: Decimal

    created_at: datetime
    items: list[OrderItemResponse]
    delivery: OrderDeliveryResponse | None = None


class OrderStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern=r"^(processing|ready_for_dispatch|dispatched|delivered)$")
    note: str | None = Field(default=None, max_length=1000)
