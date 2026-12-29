"""api watches"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "4d7e0b1f62a8"
down_revision = "9c1c342575f5"
branch_labels = None
depends_on = None

JSON = postgresql.JSONB(none_as_null=True, astext_type=sa.Text())


def upgrade() -> None:
    op.add_column("watch", sa.Column("kind", sa.String(), server_default="page", nullable=False))
    op.add_column("watch", sa.Column("request", JSON, nullable=True))
    op.add_column("watch", sa.Column("request_values", sa.LargeBinary(), nullable=True))
    op.add_column("watch", sa.Column("shape", JSON, nullable=True))
    op.add_column("area", sa.Column("path", JSON, nullable=True))
    op.add_column("area", sa.Column("new_by", sa.String(), nullable=True))
    op.add_column("preview", sa.Column("is_data", sa.Boolean(), server_default="false", nullable=False))
    op.create_table(
        "api_look",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("request", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("request_values", sa.LargeBinary(), nullable=True),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("problem", sa.String(), nullable=True),
        sa.Column("problem_detail", sa.String(), nullable=True),
        sa.Column("excerpt", sa.String(), server_default="", nullable=False),
        sa.Column("is_page", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("shape", JSON, nullable=True),
        sa.Column("answer", JSON, nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("api_look")
    op.drop_column("preview", "is_data")
    op.drop_column("area", "new_by")
    op.drop_column("area", "path")
    op.drop_column("watch", "shape")
    op.drop_column("watch", "request_values")
    op.drop_column("watch", "request")
    op.drop_column("watch", "kind")
