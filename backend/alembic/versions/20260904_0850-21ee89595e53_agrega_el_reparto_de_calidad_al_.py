from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "21ee89595e53"
down_revision: str | Sequence[str] | None = "b8e35f1c07a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("coverage_snapshots", schema=None) as batch_op:
        batch_op.add_column(sa.Column("files_lossless", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("files_lossy", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("files_unknown", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("files_hi_res", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("files_depth_unknown", sa.Integer(), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("coverage_snapshots", schema=None) as batch_op:
        batch_op.drop_column("files_depth_unknown")
        batch_op.drop_column("files_hi_res")
        batch_op.drop_column("files_unknown")
        batch_op.drop_column("files_lossy")
        batch_op.drop_column("files_lossless")
