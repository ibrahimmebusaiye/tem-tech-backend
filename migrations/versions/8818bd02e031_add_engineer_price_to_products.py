"""add engineer price to products

Revision ID: 8818bd02e031
Revises: 077078e673b8
Create Date: 2026-11-05 09:06:44.292187
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8818bd02e031"
down_revision: Union[str, Sequence[str], None] = "077078e673b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column(
            "engineer_price",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
        ),
    )

    op.execute(
        "UPDATE products SET engineer_price = price"
    )

    op.alter_column(
        "products",
        "engineer_price",
        existing_type=sa.Numeric(precision=12, scale=2),
        nullable=False,
    )


def downgrade() -> None:
    op.drop_column("products", "engineer_price")