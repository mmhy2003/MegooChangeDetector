"""time format"""

import sqlalchemy as sa
from alembic import op

revision = "b83c5e19d704"
down_revision = "4d7e0b1f62a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("account", sa.Column("time_format", sa.String(), server_default="24h", nullable=False))


def downgrade() -> None:
    op.drop_column("account", "time_format")
