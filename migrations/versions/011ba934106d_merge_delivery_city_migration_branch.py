"""merge delivery city migration branch

Revision ID: 011ba934106d
Revises: 9f1c6b8d2a40, c7a91d4e2b60
Create Date: 2026-12-04 11:49:31.464579

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '011ba934106d'
down_revision: Union[str, Sequence[str], None] = ('9f1c6b8d2a40', 'c7a91d4e2b60')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
