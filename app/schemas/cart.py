from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class CartItemAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=1000)

class CartItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(gt=0, le=1000)

class CartItemResponse(BaseModel):
    id: int
    product_id: int
    sku: str
    product_name: str
    image_url: str | None
    quantity: int
    available_quantity: int
    is_available: bool
    unit_price: Decimal | None
    line_total: Decimal | None
    price_type: str
    updated_at: datetime

class CartResponse(BaseModel):
    cart_id: int | None
    item_count: int
    subtotal: Decimal
    items: list[CartItemResponse]

class CartCheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delivery_quote_id: int = Field(gt=0)
    idempotency_key: str = Field(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")
