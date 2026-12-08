from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class InventoryBatch(Base):
    __tablename__ = "inventory_batches"

    __table_args__ = (
        Index(
            "ix_inventory_batches_product_received",
            "product_id",
            "received_at",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id"),
        index=True,
        nullable=False,
    )

    quantity_received: Mapped[int] = mapped_column(
        nullable=False,
    )

    quantity_remaining: Mapped[int] = mapped_column(
        nullable=False,
    )

    unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    supplier: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
    )

    reference: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )