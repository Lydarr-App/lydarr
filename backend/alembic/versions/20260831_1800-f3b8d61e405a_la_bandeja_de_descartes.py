import json
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
from app.db.base import NAMING_CONVENTION

revision: str = "f3b8d61e405a"
down_revision: str | Sequence[str] | None = "e7c249b1f803"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_RETIRADOS = ("recycle_retention_days", "recycle_own_folder")
_TAREA = "clean_recycle"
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
)
_ACTIONS_AFTER = (*_ACTIONS_BEFORE, "discard_restored", "discard_deleted")
_ENTITIES = ("artist", "album", "message", "track", "file", "lyrics", "root_folder")


def _rebuild_actions(actions: Sequence[str]) -> None:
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


def _forget_the_task(bind: sa.engine.Connection) -> None:
    fila = bind.execute(
        sa.text("SELECT value FROM settings WHERE key = 'disabled_tasks'")
    ).fetchone()
    if fila is not None:
        try:
            apagadas = json.loads(fila[0]) if isinstance(fila[0], str) else fila[0]
        except (TypeError, ValueError):
            apagadas = None
        if isinstance(apagadas, list) and _TAREA in apagadas:
            quedan = [nombre for nombre in apagadas if nombre != _TAREA]
            bind.execute(
                sa.text(
                    "UPDATE settings SET value = :valor WHERE key = 'disabled_tasks'"
                ),
                {"valor": json.dumps(quedan)},
            )
    aviso = bind.execute(
        sa.text(
            "SELECT id, detail FROM messages WHERE key = 'task_failed' AND read_at IS NULL"
        )
    ).fetchone()
    if aviso is None:
        return
    try:
        detalle = json.loads(aviso[1]) if isinstance(aviso[1], str) else aviso[1]
    except (TypeError, ValueError):
        return
    if not isinstance(detalle, dict):
        return
    nombres = [
        nombre.strip()
        for nombre in str(detalle.get("tasks", "")).split(",")
        if nombre.strip()
    ]
    if _TAREA not in nombres:
        return
    quedan = [nombre for nombre in nombres if nombre != _TAREA]
    if not quedan:
        bind.execute(sa.text("DELETE FROM messages WHERE id = :id"), {"id": aviso[0]})
        return
    detalle["tasks"] = ", ".join(quedan)
    bind.execute(
        sa.text("UPDATE messages SET detail = :detalle WHERE id = :id"),
        {"detalle": json.dumps(detalle), "id": aviso[0]},
    )


def _move_the_folder_out_of_lidarrs_bin(bind: sa.engine.Connection) -> None:
    bind.execute(
        sa.text(
            "UPDATE settings SET value = :nuevo WHERE key = 'recycle_folder_name' AND value IN (:viejo, :viejo_json)"
        ),
        {
            "nuevo": json.dumps("ZZLy_Recycle"),
            "viejo": "ZZ_Recycle",
            "viejo_json": json.dumps("ZZ_Recycle"),
        },
    )


def upgrade() -> None:
    op.create_table(
        "discarded_files",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("origin_path", sa.String(length=1024), nullable=False),
        sa.Column("discarded_path", sa.String(length=1024), nullable=False),
        sa.Column("discarded_path_lower", sa.String(length=1024), nullable=False),
        sa.Column("discarded_at", sa.DateTime(), nullable=False),
        sa.Column("file_id", sa.Integer(), nullable=True),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["files.id"],
            name=op.f("fk_discarded_files_file_id_files"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discarded_files")),
        sa.UniqueConstraint(
            "discarded_path", name=op.f("uq_discarded_files_discarded_path")
        ),
        sa.UniqueConstraint(
            "discarded_path_lower", name=op.f("uq_discarded_files_discarded_path_lower")
        ),
    )
    op.create_index(
        op.f("ix_discarded_files_origin_path"),
        "discarded_files",
        ["origin_path"],
        unique=False,
    )
    for clave in _RETIRADOS:
        op.execute(f"DELETE FROM settings WHERE key = '{clave}'")
    op.execute("DELETE FROM tasks WHERE name = 'clean_recycle'")
    _forget_the_task(op.get_bind())
    _move_the_folder_out_of_lidarrs_bin(op.get_bind())
    _rebuild_actions(_ACTIONS_AFTER)


def downgrade() -> None:
    op.execute(
        "DELETE FROM action_log WHERE action IN ('discard_restored', 'discard_deleted')"
    )
    _rebuild_actions(_ACTIONS_BEFORE)
    op.drop_index(op.f("ix_discarded_files_origin_path"), table_name="discarded_files")
    op.drop_table("discarded_files")
