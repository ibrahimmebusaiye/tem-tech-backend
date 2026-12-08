
"""add order total amount

Revision ID: f968bded6af7
Revises: e9f75a53f96f
Create Date: 2026-11-07 08:20:49.366845
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f968bded6af7"
down_revision: str | Sequence[str] | None = "e9f75a53f96f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add the column as nullable to support existing orders.
    op.add_column(
        "orders",
        sa.Column(
            "total_amount",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
        ),
    )

    # Existing orders have no separate delivery total.
    # Preserve their current product revenue as the initial total.
    op.execute(
        """
        UPDATE orders
        SET total_amount = revenue
        WHERE total_amount IS NULL
        """
    )

    # Enforce the required value after backfilling.
    op.alter_column(
        "orders",
        "total_amount",
        existing_type=sa.Numeric(precision=12, scale=2),
        nullable=False,
    )


def downgrade() -> None:
    op.drop_column("orders", "total_amount")
