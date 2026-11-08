
"""Enforce one active engineer application per user.

Revision ID: e15511ea9f9d
Revises: 18b8772f9aad
"""

from alembic import op
from sqlalchemy import text


revision = "e15511ea9f9d"
down_revision = "18b8772f9aad"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_engineer_applications_one_active_per_user",
        "engineer_applications",
        ["user_id"],
        unique=True,
        postgresql_where=text(
            "status IN ('pending', 'under_review')"
        ),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_engineer_applications_one_active_per_user",
        table_name="engineer_applications",
    )
