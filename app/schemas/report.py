
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class OrderStatusCount(BaseModel):
    status: str
    count: int


class PaymentStatusCount(BaseModel):
    payment_status: str
    count: int


class OrderReportResponse(BaseModel):
    date_from: datetime | None = None
    date_to: datetime | None = None

    total_orders: int
    order_statuses: list[OrderStatusCount]
    payment_statuses: list[PaymentStatusCount]



class InventoryProductReport(BaseModel):
    product_id: int
    product_name: str
    sku: str | None = None

    quantity_received: int
    quantity_remaining: int

    active_reserved_quantity: int
    expired_reserved_quantity: int
    stock_deducted_not_sales: int

    quantity_sold: int
    quantity_adjusted: int
    stock_deducted_total: int


class InventoryReportResponse(BaseModel):
    offset: int
    limit: int
    total_products: int
    total_quantity_received: int
    total_quantity_remaining: int
    total_active_reserved_quantity: int
    total_quantity_sold: int
    total_quantity_adjusted: int
    total_stock_deducted: int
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
    date_from: datetime
    date_to: datetime
    payment_verification_available: bool

    # These include only orders whose stored payment_status is "paid".
    orders_marked_paid: int
    product_value_marked_paid: Decimal
    delivery_fee_value_marked_paid: Decimal
    total_order_value_marked_paid: Decimal
    verified_payment_count: int
    verified_payment_total: Decimal
    processed_refund_total: Decimal
    net_verified_receipts: Decimal
    paid_order_cost_of_goods_sold: Decimal
    paid_order_gross_profit: Decimal
    recorded_expenses: Decimal
    operating_result_before_refunds: Decimal

    payment_status_breakdown: list[FinanceStatusSummary]

    data_note: str
