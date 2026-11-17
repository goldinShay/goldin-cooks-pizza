"""add HAWAIIAN to pizzatypeenum

Revision ID: 576d4da5299e
Revises: d452e9055f9b
Create Date: 2026-11-16 23:06:25.251048

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '576d4da5299e'
down_revision: Union[str, None] = 'd452e9055f9b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE pizzatypeenum ADD VALUE IF NOT EXISTS 'HAWAIIAN'")


def downgrade() -> None:
    pass  # Postgres cannot easily remove a value from an enum
