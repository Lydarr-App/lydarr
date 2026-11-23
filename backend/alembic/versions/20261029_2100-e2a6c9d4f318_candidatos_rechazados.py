from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e2a6c9d4f318"
down_revision: str | Sequence[str] | None = "d4c8f2a6b913"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("lyrics", sa.Column("rejected_lrclib_ids", sa.JSON()))


def downgrade() -> None:
    op.drop_column("lyrics", "rejected_lrclib_ids")
