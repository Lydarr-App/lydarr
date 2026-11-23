from __future__ import annotations
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a4c9e2b7d815"
down_revision: str | Sequence[str] | None = "e7b3f81c9a44"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "\n        DELETE FROM messages\n        WHERE id NOT IN (\n            SELECT COALESCE(\n                (SELECT m2.id FROM messages m2\n                 WHERE m2.key = m1.key AND m2.read_at IS NULL),\n                (SELECT m3.id FROM messages m3\n                 WHERE m3.key = m1.key\n                 ORDER BY m3.updated_at DESC, m3.id DESC LIMIT 1)\n            )\n            FROM messages m1\n            GROUP BY m1.key\n        )\n        "
    )
    op.execute(
        "DELETE FROM messages WHERE substr(key, 1, length('files_replaced:')) = 'files_replaced:'"
    )
    op.drop_index("uq_messages_key_unread", table_name="messages")
    with op.batch_alter_table("messages", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("occurrences", sa.Integer(), nullable=False, server_default="1")
        )
        batch_op.drop_index("ix_messages_key")
        batch_op.create_index("uq_messages_key", ["key"], unique=True)


def downgrade() -> None:
    with op.batch_alter_table("messages", schema=None) as batch_op:
        batch_op.drop_index("uq_messages_key")
        batch_op.create_index("ix_messages_key", ["key"])
        batch_op.drop_column("occurrences")
    op.create_index(
        "uq_messages_key_unread",
        "messages",
        ["key"],
        unique=True,
        sqlite_where=sa.text("read_at IS NULL"),
    )
