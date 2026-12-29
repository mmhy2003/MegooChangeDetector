"""media of an api"""

import sqlalchemy as sa
from alembic import op

revision = "e2a7d41c9b36"
down_revision = "b83c5e19d704"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("area", sa.Column("show_as", sa.String(), server_default="text", nullable=False))
    op.add_column("area", sa.Column("address", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("area", "address")
    op.drop_column("area", "show_as")
