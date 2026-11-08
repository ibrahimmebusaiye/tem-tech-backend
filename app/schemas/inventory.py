from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class InventoryReceive(BaseModel):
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


class InventoryDeduction(BaseModel):
    quantity: int = Field(gt=0)
    sale_type: str = Field(default="customer", pattern="^(customer|engineer)$")

class InventoryDeductionResponse(BaseModel):
    product_id: int
    quantity_sold: int
    cost_of_goods_sold: Decimal
    selling_price: Decimal
    revenue: Decimal
    gross_profit: Decimal

class InventorySummaryResponse(BaseModel):
    product_id: int
    product_name: str
    sku: str
    total_quantity_received: int
    quantity_remaining: int
    quantity_sold: int