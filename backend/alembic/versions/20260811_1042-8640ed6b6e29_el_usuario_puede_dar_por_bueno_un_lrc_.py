from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "8640ed6b6e29"
down_revision: str | Sequence[str] | None = "1d218b66865e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("files", schema=None) as batch_op:
        batch_op.add_column(sa.Column("lrc_accepted_at", sa.DateTime(), nullable=True))
        batch_op.create_index("ix_files_lrc_accepted_at", ["lrc_accepted_at"])


def downgrade() -> None:
    with op.batch_alter_table("files", schema=None) as batch_op:
        batch_op.drop_index("ix_files_lrc_accepted_at")
        batch_op.drop_column("lrc_accepted_at")
