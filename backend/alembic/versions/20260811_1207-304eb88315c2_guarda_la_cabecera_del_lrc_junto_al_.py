from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "304eb88315c2"
down_revision: str | Sequence[str] | None = "b73e9d9d207f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("file_lyrics", schema=None) as batch_op:
        batch_op.add_column(sa.Column("lrc_tool", sa.String(length=50), nullable=True))
        batch_op.add_column(
            sa.Column("lrc_tool_version", sa.String(length=50), nullable=True)
        )
        batch_op.add_column(sa.Column("lrc_tags", sa.JSON(), nullable=True))
        batch_op.create_index("ix_file_lyrics_lrc_tool", ["lrc_tool"])


def downgrade() -> None:
    with op.batch_alter_table("file_lyrics", schema=None) as batch_op:
        batch_op.drop_index("ix_file_lyrics_lrc_tool")
        batch_op.drop_column("lrc_tags")
        batch_op.drop_column("lrc_tool_version")
        batch_op.drop_column("lrc_tool")
