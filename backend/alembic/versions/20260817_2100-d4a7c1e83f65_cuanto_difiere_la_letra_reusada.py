from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "d4a7c1e83f65"
down_revision: str | Sequence[str] | None = "c8f1a4e29b73"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("file_lyrics", schema=None) as batch_op:
        batch_op.add_column(sa.Column("duration_gap_s", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("file_lyrics", schema=None) as batch_op:
        batch_op.drop_column("duration_gap_s")
