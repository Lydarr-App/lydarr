from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e7c249b1f803"
down_revision: str | Sequence[str] | None = "d5f1a83c2e64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "files",
        sa.Column("missing_scans", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("files", "missing_scans")
