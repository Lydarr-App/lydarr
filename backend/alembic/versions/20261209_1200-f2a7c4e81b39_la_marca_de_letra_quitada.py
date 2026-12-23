from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "f2a7c4e81b39"
down_revision: str | Sequence[str] | None = "e83a5f1c9d27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("file_lyrics") as batch_op:
        batch_op.add_column(
            sa.Column("retire_file", sa.Boolean(), nullable=False, server_default="0")
        )
    op.execute(
        "\n        UPDATE file_lyrics SET retire_file = 1\n        WHERE pending_write = 1\n          AND lrc_path IS NOT NULL\n          AND lyrics_id IN (\n            SELECT id FROM lyrics\n            WHERE status = 'not_found'\n              AND source IS NULL\n              AND synced_content IS NULL\n              AND plain_content IS NULL\n          )\n        "
    )


def downgrade() -> None:
    with op.batch_alter_table("file_lyrics") as batch_op:
        batch_op.drop_column("retire_file")
