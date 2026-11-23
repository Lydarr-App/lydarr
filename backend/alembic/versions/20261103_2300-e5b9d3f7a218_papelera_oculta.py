from collections.abc import Sequence
from alembic import op

revision: str = "e5b9d3f7a218"
down_revision: str | Sequence[str] | None = "d7a3c5e9f241"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "\n        INSERT INTO settings (key, value, created_at, updated_at)\n        SELECT 'recycle_folder_name', '\"ZZLy_Recycle\"',\n               CURRENT_TIMESTAMP, CURRENT_TIMESTAMP\n        WHERE EXISTS (\n            SELECT 1 FROM settings\n            WHERE key = 'own_root_folders' AND value IS NOT NULL\n              AND replace(value, ' ', '') NOT IN ('[]', 'null', '\"\"', '')\n        )\n        AND NOT EXISTS (SELECT 1 FROM settings WHERE key = 'recycle_folder_name')\n        "
    )
    op.execute(
        "\n        INSERT INTO settings (key, value, created_at, updated_at)\n        SELECT 'plex_enabled', 'true', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP\n        WHERE EXISTS (\n            SELECT 1 FROM settings\n            WHERE key = 'plex_url' AND value IS NOT NULL\n              AND value NOT IN ('\"\"', 'null', '')\n        )\n        AND NOT EXISTS (SELECT 1 FROM settings WHERE key = 'plex_enabled')\n        "
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM settings\n        WHERE key = 'recycle_folder_name' AND value = '\"ZZLy_Recycle\"'"
    )
    op.execute("DELETE FROM settings WHERE key = 'plex_enabled' AND value = 'true'")
