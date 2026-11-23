from __future__ import annotations
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "b7d2f4e9c106"
down_revision: str | Sequence[str] | None = "a4c9e2b7d815"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("files", sa.Column("lost_track_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("files", "lost_track_id")
