from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
from app.db.base import NAMING_CONVENTION

revision: str = "a9c3e7f5b142"
down_revision: str | Sequence[str] | None = "f2a7c4e81b39"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_ACTIONS_BEFORE = (
    "lyrics_written",
    "lyrics_replaced",
    "lrc_moved",
    "lrc_recycled",
    "sync_run",
    "scan_run",
    "reconcile_run",
    "review_resolved",
    "backup_created",
    "service_down",
    "service_recovered",
    "message_read",
    "file_recycled",
    "task_failed",
    "log_level_restored",
    "root_folder_removed",
    "file_replaced",
    "lyrics_captured",
    "discard_restored",
    "discard_deleted",
    "empty_folder_removed",
    "file_moved_to_collection",
    "file_renamed_in_collection",
    "file_tags_fixed",
    "lyrics_lookup_run",
    "api_key_regenerated",
    "webhook_token_regenerated",
    "sign_in_removed",
    "lyrics_edited",
    "embedded_lyrics_changed",
    "plex_notified",
    "file_deleted",
    "lrc_deleted",
    "recycle_bin_turned_off",
)
_NEW = ("backup_restored", "backup_deleted")
_ACTIONS_AFTER = (*_ACTIONS_BEFORE, *_NEW)
_ENTITIES = ("artist", "album", "message", "track", "file", "lyrics", "root_folder")


def _rebuild(actions: Sequence[str]) -> None:
    with op.batch_alter_table(
        "action_log", schema=None, naming_convention=NAMING_CONVENTION
    ) as batch_op:
        batch_op.drop_constraint("ck_action_log_action_type", type_="check")
        batch_op.drop_constraint("ck_action_log_action_entity_type", type_="check")
        batch_op.create_check_constraint(
            "action_type", sa.column("action").in_(actions)
        )
        batch_op.create_check_constraint(
            "action_entity_type", sa.column("entity_type").in_(_ENTITIES)
        )


def upgrade() -> None:
    _rebuild(_ACTIONS_AFTER)


def downgrade() -> None:
    nombres = ", ".join((f"'{nombre}'" for nombre in _NEW))
    op.execute(f"DELETE FROM action_log WHERE action IN ({nombres})")
    _rebuild(_ACTIONS_BEFORE)
