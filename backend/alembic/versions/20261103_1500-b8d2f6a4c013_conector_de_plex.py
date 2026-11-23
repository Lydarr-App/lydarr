from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
from app.db.base import NAMING_CONVENTION

revision: str = "b8d2f6a4c013"
down_revision: str | Sequence[str] | None = "f7b3d5e9a142"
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
)
_ACTIONS_AFTER = (*_ACTIONS_BEFORE, "plex_notified")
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
    op.create_table(
        "plex_pending",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("folder", sa.String(length=4096), nullable=False),
        sa.Column("folder_key", sa.String(length=4096), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plex_pending")),
        sa.UniqueConstraint("folder_key", name=op.f("uq_plex_pending_folder_key")),
    )
    op.drop_table("notification_targets")


def downgrade() -> None:
    op.create_table(
        "notification_targets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("url", sa.String(length=1024), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("events", sa.JSON(), nullable=True),
        sa.Column("last_test_at", sa.DateTime(), nullable=True),
        sa.Column("last_status", sa.String(length=50), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notification_targets")),
        sa.UniqueConstraint("name", name=op.f("uq_notification_targets_name")),
    )
    op.drop_table("plex_pending")
    op.execute("DELETE FROM action_log WHERE action = 'plex_notified'")
    _rebuild(_ACTIONS_BEFORE)
