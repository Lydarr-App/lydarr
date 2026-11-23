from __future__ import annotations
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e8c4a1b7d295"
down_revision: str | Sequence[str] | None = "d5b2e8f14a73"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("files", sa.Column("tag_year", sa.Integer(), nullable=True))
    op.add_column(
        "files",
        sa.Column(
            "tag_year_read", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )


def downgrade() -> None:
    op.drop_column("files", "tag_year_read")
    op.drop_column("files", "tag_year")
