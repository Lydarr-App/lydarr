from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a9d3e6b2c741"
down_revision: str | Sequence[str] | None = "e4a7c2d95b18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "\n            UPDATE file_lyrics SET pending_write = 1\n            WHERE lrc_path IS NOT NULL\n              AND file_id IN (SELECT id FROM files WHERE status = 'present')\n              AND lyrics_id IN (\n                SELECT id FROM lyrics\n                WHERE (\n                    source IS NOT NULL\n                    AND synced_content IS NULL\n                    AND plain_content IS NOT NULL\n                  )\n                  OR status IN ('instrumental', 'instrumental_confirmed')\n              )\n              AND (\n                lower(lrc_path) LIKE '%.lrc'\n                OR lyrics_id IN (\n                  SELECT id FROM lyrics\n                  WHERE status IN ('instrumental', 'instrumental_confirmed')\n                )\n              )\n            "
        )
    )


def downgrade() -> None:
    pass
