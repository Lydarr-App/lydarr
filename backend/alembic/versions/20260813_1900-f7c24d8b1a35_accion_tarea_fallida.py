from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
from app.db.base import NAMING_CONVENTION

revision: str = "f7c24d8b1a35"
down_revision: str | Sequence[str] | None = "e5b91c3a7d18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_BEFORE = (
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
)
_AFTER = (*_BEFORE, "task_failed")
_ENTITIES = ("artist", "album", "message", "track", "file", "lyrics")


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
    _rebuild(_AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM action_log WHERE action = 'task_failed'")
    _rebuild(_BEFORE)
