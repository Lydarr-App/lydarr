from __future__ import annotations
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e6b3d8a1c427"
down_revision: str | Sequence[str] | None = "d4a7c2e9f815"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "files", sa.Column("lrc_accepted_fingerprint", sa.String(64), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("files", "lrc_accepted_fingerprint")
