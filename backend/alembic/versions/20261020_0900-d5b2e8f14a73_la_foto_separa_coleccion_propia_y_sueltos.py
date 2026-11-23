from __future__ import annotations
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "d5b2e8f14a73"
down_revision: str | Sequence[str] | None = "c3f8a2d61e47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("coverage_snapshots") as batch_op:
        batch_op.add_column(sa.Column("files_own", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("files_loose", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("coverage_snapshots") as batch_op:
        batch_op.drop_column("files_loose")
        batch_op.drop_column("files_own")
