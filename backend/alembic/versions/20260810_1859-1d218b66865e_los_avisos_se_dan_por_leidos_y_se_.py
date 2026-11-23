from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "1d218b66865e"
down_revision: str | Sequence[str] | None = "0a948dc462ef"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("messages", schema=None) as batch_op:
        batch_op.add_column(sa.Column("read_at", sa.DateTime(), nullable=True))
        batch_op.drop_constraint("uq_messages_key", type_="unique")
        batch_op.create_index("ix_messages_key", ["key"])
        batch_op.create_index("ix_messages_read_at", ["read_at"])
    op.create_index(
        "uq_messages_key_unread",
        "messages",
        ["key"],
        unique=True,
        sqlite_where=sa.text("read_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_messages_key_unread", table_name="messages")
    op.execute("DELETE FROM messages WHERE read_at IS NOT NULL")
    with op.batch_alter_table("messages", schema=None) as batch_op:
        batch_op.drop_index("ix_messages_read_at")
        batch_op.drop_index("ix_messages_key")
        batch_op.create_unique_constraint("uq_messages_key", ["key"])
        batch_op.drop_column("read_at")
