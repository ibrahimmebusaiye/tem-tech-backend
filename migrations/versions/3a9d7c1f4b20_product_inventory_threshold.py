"""add product inventory threshold and optional engineer price

Revision ID: 3a9d7c1f4b20
Revises: c1d2e3f4a5b6
Create Date: 2026-11-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3a9d7c1f4b20"
down_revision: str | Sequence[str] | None = "c1d2e3f4a5b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "products",
        "engineer_price",
        existing_type=sa.Numeric(precision=12, scale=2),
        nullable=True,
    )
    op.add_column(
        "products",
        sa.Column(
            "low_stock_threshold",
            sa.Integer(),
            nullable=False,
            server_default="5",
        ),
    )
    op.create_check_constraint(
        "ck_products_price_positive",
        "products",
        "price > 0",
    )
    op.create_check_constraint(
        "ck_products_engineer_price_positive",
        "products",
        "engineer_price IS NULL OR engineer_price > 0",
    )
    op.create_check_constraint(
        "ck_products_low_stock_threshold_nonnegative",
        "products",
        "low_stock_threshold >= 0",
    )
    op.create_index(
        "ix_products_active_category",
        "products",
        ["is_active", "category"],
        unique=False,
    )


def downgrade() -> None:
    # Restore a valid engineer price before enforcing NOT NULL.
    op.execute(
        "UPDATE products SET engineer_price = price "
        "WHERE engineer_price IS NULL"
    )
    op.drop_index("ix_products_active_category", table_name="products")
    op.drop_constraint(
        "ck_products_low_stock_threshold_nonnegative",
        "products",
        type_="check",
    )
    op.drop_constraint(
        "ck_products_engineer_price_positive",
        "products",
        type_="check",
    )
    op.drop_constraint(
        "ck_products_price_positive",
        "products",
        type_="check",
    )
    op.drop_column("products", "low_stock_threshold")
    op.alter_column(
        "products",
        "engineer_price",
        existing_type=sa.Numeric(precision=12, scale=2),
        nullable=False,
    )
