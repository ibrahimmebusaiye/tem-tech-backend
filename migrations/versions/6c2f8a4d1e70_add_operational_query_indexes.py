"""add operational query indexes

Revision ID: 6c2f8a4d1e70
Revises: 5e7a1c9d3f20
Create Date: 2026-11-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "6c2f8a4d1e70"
down_revision: str | Sequence[str] | None = "5e7a1c9d3f20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_orders_customer_created",
        "orders",
        ["customer_id", "created_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_orders_status_created",
        "orders",
        ["status", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_orders_payment_status_created",
        "orders",
        ["payment_status", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_batches_product_received",
        "inventory_batches",
        ["product_id", "received_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_inventory_batches_product_received",
        table_name="inventory_batches",
    )
    op.drop_index(
        "ix_orders_payment_status_created",
        table_name="orders",
    )
    op.drop_index(
        "ix_orders_status_created",
        table_name="orders",
    )
    op.drop_index(
        "ix_orders_customer_created",
        table_name="orders",
    )
