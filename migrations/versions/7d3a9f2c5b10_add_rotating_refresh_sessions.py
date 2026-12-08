"""Revision ID: 7d3a9f2c5b10
Revises: 6c2f8a4d1e70
Create Date: 2026-11-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7d3a9f2c5b10"
down_revision: str | Sequence[str] | None = "6c2f8a4d1e70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("user_sessions", sa.Column("refresh_token_hash", sa.String(length=64), nullable=True))
    op.add_column("user_sessions", sa.Column("previous_refresh_token_hash", sa.String(length=64), nullable=True))
    op.add_column("user_sessions", sa.Column("refresh_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("user_sessions", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint("uq_user_sessions_refresh_token_hash", "user_sessions", ["refresh_token_hash"])
    op.create_unique_constraint("uq_user_sessions_previous_refresh_token_hash", "user_sessions", ["previous_refresh_token_hash"])
    op.create_index("ix_user_sessions_refresh_expiry", "user_sessions", ["refresh_expires_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_user_sessions_refresh_expiry", table_name="user_sessions")
    op.drop_constraint("uq_user_sessions_previous_refresh_token_hash", "user_sessions", type_="unique")
    op.drop_constraint("uq_user_sessions_refresh_token_hash", "user_sessions", type_="unique")
    op.drop_column("user_sessions", "last_seen_at")
    op.drop_column("user_sessions", "refresh_expires_at")
    op.drop_column("user_sessions", "previous_refresh_token_hash")
    op.drop_column("user_sessions", "refresh_token_hash")
