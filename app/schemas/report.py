from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel


class OrderStatusCount(BaseModel):
    status: str
    count: int


class PaymentStatusCount(BaseModel):
    payment_status: str
    count: int


class OrderReportResponse(BaseModel):
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None

    total_orders: int
    order_statuses: list[OrderStatusCount]
    payment_statuses: list[PaymentStatusCount]


class InventoryProductReport(BaseModel):
    product_id: int
    product_name: str
    sku: Optional[str] = None

    quantity_received: int
    quantity_remaining: int
    active_reserved_quantity: int

    stock_deducted_not_sales: int


class InventoryReportResponse(BaseModel):
    total_products: int
    total_quantity_received: int
    total_quantity_remaining: int
    total_active_reserved_quantity: int
    total_stock_deducted_not_sales: int

    products: list[InventoryProductReport]


class FinanceStatusSummary(BaseModel):
    payment_status: str
    order_count: int

    # These are recorded order values, not proof of money received.
    order_product_value: Decimal
    order_delivery_fee_value: Decimal
    order_total_value: Decimal


class FinanceReportResponse(BaseModel):
    payment_verification_available: bool

    # These include only orders whose stored payment_status is "paid".
    orders_marked_paid: int
    product_value_marked_paid: Decimal
    delivery_fee_value_marked_paid: Decimal
    total_order_value_marked_paid: Decimal

    payment_status_breakdown: list[FinanceStatusSummary]

    data_note: str