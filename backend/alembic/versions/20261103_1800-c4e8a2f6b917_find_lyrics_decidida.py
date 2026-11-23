from collections.abc import Sequence
from alembic import op

revision: str = "c4e8a2f6b917"
down_revision: str | Sequence[str] | None = "b8d2f6a4c013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "\n        INSERT INTO settings (key, value, created_at, updated_at)\n        SELECT 'find_lyrics_decided', 'true', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP\n        WHERE EXISTS (\n            SELECT 1 FROM settings\n            WHERE key = 'lidarr_url' AND json_valid(value)\n              AND TRIM(COALESCE(json_extract(value, '$'), '')) <> ''\n        )\n        AND NOT EXISTS (SELECT 1 FROM settings WHERE key = 'find_lyrics_decided')\n        "
    )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'find_lyrics_decided'")
