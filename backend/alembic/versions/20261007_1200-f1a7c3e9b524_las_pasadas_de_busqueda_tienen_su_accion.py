from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
from app.db.base import NAMING_CONVENTION

revision: str = "f1a7c3e9b524"
down_revision: str | Sequence[str] | None = "c3e8a1f5d207"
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
)
_ACTIONS_AFTER = (*_ACTIONS_BEFORE, "lyrics_lookup_run")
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
    op.execute(
        "UPDATE action_log SET action = 'lyrics_lookup_run' WHERE action = 'lyrics_written' AND CASE WHEN json_valid(detail) THEN json_extract(detail, '$.event') END = 'resolve_run'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE action_log SET action = 'lyrics_written' WHERE action = 'lyrics_lookup_run'"
    )
    _rebuild(_ACTIONS_BEFORE)
