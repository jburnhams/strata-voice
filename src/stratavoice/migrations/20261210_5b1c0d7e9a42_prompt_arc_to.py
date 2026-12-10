"""prompt arc_to: the feeling a passage ends in

Revision ID: 5b1c0d7e9a42
Revises: 31ec8b872daf
Create Date: 2026-12-10 14:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5b1c0d7e9a42"
down_revision: str | Sequence[str] | None = "31ec8b872daf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("prompts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("arc_to", sa.String(length=40), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("prompts", schema=None) as batch_op:
        batch_op.drop_column("arc_to")
