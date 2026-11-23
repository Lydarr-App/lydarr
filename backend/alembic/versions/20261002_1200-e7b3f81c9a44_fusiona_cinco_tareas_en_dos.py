import json
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e7b3f81c9a44"
down_revision: str | Sequence[str] | None = "d5a1c7f34b12"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_ABSORBIDAS = {
    "validate_lrc": "reconcile_state",
    "orphan_lyrics": "reconcile_state",
    "clean_recycle": "cleanup",
    "clean_artwork": "cleanup",
    "purge_old_records": "cleanup",
}
_AJUSTES = (
    "lrc_validation_cron",
    "orphan_lyrics_cron",
    "clean_recycle_cron",
    "artwork_cleanup_cron",
    "purge_cron",
)
_INTERNAS = ("check_lidarr", "enforce_log_level", "write_lyrics", "capture_coverage")


def _heredar_el_apagado(bind: sa.engine.Connection) -> None:
    fila = bind.execute(
        sa.text("SELECT value FROM settings WHERE key = 'disabled_tasks'")
    ).fetchone()
    if fila is None:
        return
    try:
        apagadas = json.loads(fila[0]) if isinstance(fila[0], str) else fila[0]
    except (TypeError, ValueError):
        return
    if not isinstance(apagadas, list):
        return
    quedan = [
        nombre
        for nombre in apagadas
        if nombre not in _ABSORBIDAS and nombre not in _INTERNAS
    ]
    for retirada, heredera in _ABSORBIDAS.items():
        if retirada in apagadas and heredera not in quedan:
            quedan.append(heredera)
    if quedan == apagadas:
        return
    bind.execute(
        sa.text("UPDATE settings SET value = :valor WHERE key = 'disabled_tasks'"),
        {"valor": json.dumps(quedan)},
    )


def _limpiar_el_aviso(bind: sa.engine.Connection) -> None:
    aviso = bind.execute(
        sa.text(
            "SELECT id, detail FROM messages WHERE key = 'task_failed' AND read_at IS NULL"
        )
    ).fetchone()
    if aviso is None:
        return
    aviso_id = aviso[0]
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
    quedan = [nombre for nombre in nombres if nombre not in _ABSORBIDAS]
    if quedan == nombres:
        return
    if not quedan:
        bind.execute(sa.text("DELETE FROM messages WHERE id = :id"), {"id": aviso_id})
        return
    limpio = {**detalle, "tasks": ", ".join(quedan)}
    frase = limpio.get("detail")
    if isinstance(frase, str) and any((nombre in frase for nombre in _ABSORBIDAS)):
        del limpio["detail"]
    bind.execute(
        sa.text("UPDATE messages SET detail = :detalle WHERE id = :id"),
        {"detalle": json.dumps(limpio), "id": aviso_id},
    )


def upgrade() -> None:
    bind = op.get_bind()
    _heredar_el_apagado(bind)
    _limpiar_el_aviso(bind)
    for ajuste in _AJUSTES:
        bind.execute(
            sa.text("DELETE FROM settings WHERE key = :clave"), {"clave": ajuste}
        )
    for retirada in _ABSORBIDAS:
        bind.execute(
            sa.text("DELETE FROM tasks WHERE name = :nombre"), {"nombre": retirada}
        )


def downgrade() -> None:
    pass
