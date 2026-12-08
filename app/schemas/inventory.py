from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class InventoryReceive(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(gt=0)
    unit_cost: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    supplier: str | None = Field(default=None, max_length=200)
    reference: str | None = Field(default=None, max_length=100)


class InventoryBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    quantity_received: int
    quantity_remaining: int
    unit_cost: Decimal
    supplier: str | None
    reference: str | None
    received_at: datetime


class InventorySummaryResponse(BaseModel):
    product_id: int
    product_name: str
    sku: str
    total_quantity_received: int
    quantity_remaining: int
    quantity_reserved: int
    quantity_available: int
    quantity_deducted: int
    low_stock_threshold: int
    is_low_stock: bool


class InventoryAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(gt=0, le=1_000_000)
    reason: str = Field(min_length=10, max_length=500)

class InventoryAdjustmentResponse(BaseModel):
    product_id: int
    quantity_adjusted: int
    reason: str

class InventoryMovementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_id: int
    inventory_batch_id: int | None
    order_id: int | None
    movement_type: str
    quantity_delta: int
    reference: str | None
    note: str | None
    created_at: datetime
