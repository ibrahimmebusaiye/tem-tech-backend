
from datetime import datetime
from decimal import Decimal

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
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class InventoryReservation(Base):
    __tablename__ = "inventory_reservations"

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_inventory_reservations_quantity_positive",
        ),
        CheckConstraint(
            "status IN ('active', 'committed', 'released', 'expired')",
            name="ck_inventory_reservations_status",
        ),
        UniqueConstraint(
            "order_item_id",
            "inventory_batch_id",
            name="uq_inventory_reservation_order_item_batch",
        ),
        Index(
            "ix_inventory_reservations_batch_status_expiry",
            "inventory_batch_id",
            "status",
            "expires_at",
        ),
        Index(
            "ix_inventory_reservations_status_expiry",
            "status",
            "expires_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    order_item_id: Mapped[int] = mapped_column(
        ForeignKey("order_items.id"),
        index=True,
        nullable=False,
    )

    inventory_batch_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_batches.id"),
        index=True,
        nullable=False,
    )

    quantity: Mapped[int] = mapped_column(nullable=False)

    unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="active",
        server_default="active",
        nullable=False,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    committed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
