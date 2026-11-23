from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "64db1b5dfce7"
down_revision: str | Sequence[str] | None = "d698ba585235"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("files", schema=None) as batch_op:
        batch_op.add_column(sa.Column("has_lrc", sa.Boolean(), nullable=False))
        batch_op.add_column(sa.Column("lrc_synced", sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column("lrc_valid", sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column("lrc_issues", sa.JSON(), nullable=True))
        batch_op.create_index(batch_op.f("ix_files_has_lrc"), ["has_lrc"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("files", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_files_has_lrc"))
        batch_op.drop_column("lrc_issues")
        batch_op.drop_column("lrc_valid")
        batch_op.drop_column("lrc_synced")
        batch_op.drop_column("has_lrc")
