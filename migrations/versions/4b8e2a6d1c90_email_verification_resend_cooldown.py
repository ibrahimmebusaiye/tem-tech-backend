"""add email verification resend cooldown timestamp

Revision ID: 4b8e2a6d1c90
Revises: 3a9d7c1f4b20
Create Date: 2026-11-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4b8e2a6d1c90"
down_revision: str | Sequence[str] | None = "3a9d7c1f4b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("verification_email_sent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "verification_email_sent_at")
