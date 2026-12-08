
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base

if TYPE_CHECKING:
    from app.models.delivery import OrderDelivery

class Order(Base):
    __tablename__ = "orders"

    __table_args__ = (
        Index("ix_orders_customer_created", "customer_id", "created_at", "id"),
        Index("ix_orders_status_created", "status", "created_at"),
        Index("ix_orders_payment_status_created", "payment_status", "created_at"),
        UniqueConstraint("checkout_idempotency_key", name="uq_orders_checkout_idempotency_key"),
        CheckConstraint(
            "payment_status IN "
            "('unpaid', 'pending', 'paid', 'failed', "
            "'refunded', 'partially_refunded')",
            name="ck_orders_payment_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    checkout_idempotency_key: Mapped[str | None] = mapped_column(String(100), nullable=True)

    order_number: Mapped[str] = mapped_column(
        String(40), unique=True, index=True, nullable=False
    )

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), index=True, nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False,
    )

    payment_status: Mapped[str] = mapped_column(
        String(30), default="unpaid", server_default="unpaid",
        nullable=False,
    )

    # Product subtotal only. Delivery is not product revenue.
    revenue: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    # Total amount the customer must pay, including delivery.
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    cost_of_goods_sold: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    gross_profit: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        nullable=False,
    )

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
    )

    delivery: Mapped["OrderDelivery | None"] = relationship(
        "OrderDelivery",
        uselist=False,
        cascade="all, delete-orphan",
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id"), index=True, nullable=False
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id"), nullable=False
    )

    product_name: Mapped[str] = mapped_column(
        String(200), nullable=False
    )

    sku: Mapped[str] = mapped_column(
        String(100), nullable=False
    )

    quantity: Mapped[int] = mapped_column(nullable=False)

    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    revenue: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    cost_of_goods_sold: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    gross_profit: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    order: Mapped["Order"] = relationship(
        back_populates="items"
    )

    batch_allocations: Mapped[
        list["OrderItemBatchAllocation"]
    ] = relationship(
        back_populates="order_item",
        cascade="all, delete-orphan",
    )


class OrderItemBatchAllocation(Base):
    __tablename__ = "order_item_batch_allocations"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    order_item_id: Mapped[int] = mapped_column(
        ForeignKey("order_items.id"), index=True, nullable=False
    )

    inventory_batch_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_batches.id"), nullable=False
    )

    quantity: Mapped[int] = mapped_column(nullable=False)

    unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    total_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    order_item: Mapped["OrderItem"] = relationship(
        back_populates="batch_allocations"
    )
