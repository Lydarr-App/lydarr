from __future__ import annotations
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a7e1c5f30b92"
down_revision: str | Sequence[str] | None = "e6b3d8a1c427"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tracks", sa.Column("lidarr_cutoff_unmet", sa.Boolean(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("tracks", "lidarr_cutoff_unmet")
