from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "c3f8a1d7e925"
down_revision: str | Sequence[str] | None = "a9d3e6b2c741"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "files",
        sa.Column(
            "embedded_lyrics_junk",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.get_bind().execute(
        sa.text("DELETE FROM settings WHERE key = 'write_to_audio_tags'")
    )


def downgrade() -> None:
    op.drop_column("files", "embedded_lyrics_junk")
