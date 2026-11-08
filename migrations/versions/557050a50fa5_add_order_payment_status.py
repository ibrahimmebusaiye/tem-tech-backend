
"""add order payment status

Revision ID: 557050a50fa5
Revises: 18d8b21a64bb
Create Date: 2026-11-06
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "557050a50fa5"
down_revision: Union[str, Sequence[str], None] = "18d8b21a64bb"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add payment status. Existing orders receive "unpaid".
    op.add_column(
        "orders",
        sa.Column(
            "payment_status",
            sa.String(length=30),
            server_default="unpaid",
            nullable=False,
        ),
    )

    op.create_check_constraint(
        "ck_orders_payment_status",
        "orders",
        "payment_status IN "
        "('unpaid', 'pending', 'paid', 'failed', "
        "'refunded', 'partially_refunded')",
    )

    # New orders default to pending.
    # Existing order statuses are deliberately preserved.
    op.alter_column(
        "orders",
        "status",
        existing_type=sa.String(length=30),
        server_default="pending",
    )


def downgrade() -> None:
    op.alter_column(
        "orders",
        "status",
        existing_type=sa.String(length=30),
        server_default=None,
    )

    op.drop_constraint(
        "ck_orders_payment_status",
        "orders",
        type_="check",
    )

    op.drop_column("orders", "payment_status")
