"""Create admin-managed delivery cities.

Revision ID: c7a91d4e2b60
Revises: f968bded6af7
"""

from alembic import op
import sqlalchemy as sa


revision = "c7a91d4e2b60"
down_revision = "f968bded6af7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "delivery_cities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "country",
            sa.String(length=100),
            server_default="Nigeria",
            nullable=False,
        ),
        sa.Column("state", sa.String(length=100), nullable=False),
        sa.Column("lga", sa.String(length=100), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("latitude", sa.Numeric(10, 7), nullable=True),
        sa.Column("longitude", sa.Numeric(10, 7), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=True,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "country",
            "state",
            "lga",
            "city",
            name="uq_delivery_cities_country_state_lga_city",
        ),
        sa.CheckConstraint(
            "(latitude IS NULL AND longitude IS NULL) OR "
            "(latitude IS NOT NULL AND longitude IS NOT NULL)",
            name="ck_delivery_cities_coordinate_pair",
        ),
    )

    op.create_index(
        "ix_delivery_cities_id",
        "delivery_cities",
        ["id"],
        unique=False,
    )

    op.create_index(
        "ix_delivery_cities_state_lga_active",
        "delivery_cities",
        ["state", "lga", "is_active"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_delivery_cities_state_lga_active",
        table_name="delivery_cities",
    )
    op.drop_index(
        "ix_delivery_cities_id",
        table_name="delivery_cities",
    )
    op.drop_table("delivery_cities")