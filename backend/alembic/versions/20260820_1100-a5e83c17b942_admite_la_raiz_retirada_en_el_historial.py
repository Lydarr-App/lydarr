from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
from app.db.base import NAMING_CONVENTION

revision: str = "a5e83c17b942"
down_revision: str | Sequence[str] | None = "372c253a2f51"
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
)
_ACTIONS_AFTER = (*_ACTIONS_BEFORE, "root_folder_removed")
_ENTITIES_BEFORE = ("artist", "album", "message", "track", "file", "lyrics")
_ENTITIES_AFTER = (*_ENTITIES_BEFORE, "root_folder")


def _rebuild(actions: Sequence[str], entities: Sequence[str]) -> None:
    with op.batch_alter_table(
        "action_log", schema=None, naming_convention=NAMING_CONVENTION
    ) as batch_op:
        batch_op.drop_constraint("ck_action_log_action_type", type_="check")
        batch_op.drop_constraint("ck_action_log_action_entity_type", type_="check")
        batch_op.create_check_constraint(
            "action_type", sa.column("action").in_(actions)
        )
        batch_op.create_check_constraint(
            "action_entity_type", sa.column("entity_type").in_(entities)
        )


def upgrade() -> None:
    _rebuild(_ACTIONS_AFTER, _ENTITIES_AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM action_log WHERE action = 'root_folder_removed'")
    op.execute("DELETE FROM action_log WHERE entity_type = 'root_folder'")
    _rebuild(_ACTIONS_BEFORE, _ENTITIES_BEFORE)
