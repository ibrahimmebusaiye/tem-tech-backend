
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class OrderItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class OrderCreate(BaseModel):
    delivery_quote_id: int = Field(gt=0)
    items: list[OrderItemCreate] = Field(min_length=1)


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: str
    sku: str
    quantity: int
    unit_price: Decimal
    revenue: Decimal
    cost_of_goods_sold: Decimal
    gross_profit: Decimal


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

    revenue: Decimal
    total_amount: Decimal
    cost_of_goods_sold: Decimal
    gross_profit: Decimal

    created_at: datetime
    items: list[OrderItemResponse]
    delivery: OrderDeliveryResponse | None = None
