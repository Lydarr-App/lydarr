from __future__ import annotations
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "d4a7c2e9f815"
down_revision: str | Sequence[str] | None = "b9d2f7a4c613"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tracks", sa.Column("lidarr_date_added", sa.DateTime(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("tracks", "lidarr_date_added")
