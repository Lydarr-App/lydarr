import json
import os
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "b5e2d8a4c731"
down_revision: str | Sequence[str] | None = "c9e4a1f7b253"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_MOTIVOS = (
    "replaced",
    "format_changed",
    "instrumental",
    "removed",
    "orphan",
    "loose",
    "deleted",
    "hygiene",
    "review",
    "foreign_txt",
)


def _clave(ruta: str) -> str:
    return os.path.normpath(ruta).lower()


def _motivos_del_historial(conexion: sa.Connection) -> dict[str, str]:
    motivos: dict[str, str] = {}
    filas = conexion.execute(
        sa.text(
            "SELECT action, entity_id, detail FROM action_log WHERE action IN ('lrc_recycled', 'file_recycled') ORDER BY id"
        )
    )
    for accion, entidad, crudo in filas:
        detalle = json.loads(crudo) if isinstance(crudo, str) else crudo
        if not isinstance(detalle, dict):
            continue
        if accion == "lrc_recycled":
            if isinstance(detalle.get("moved_to"), str):
                motivo = detalle.get("reason") or "replaced"
                if motivo in _MOTIVOS:
                    motivos[_clave(detalle["moved_to"])] = motivo
            elif isinstance(detalle.get("to"), str):
                motivos[_clave(detalle["to"])] = "loose"
        elif entidad is not None:
            for clave in ("to", "lyric"):
                if isinstance(detalle.get(clave), str):
                    motivos[_clave(detalle[clave])] = "deleted"
    return motivos


def upgrade() -> None:
    with op.batch_alter_table("discarded_files") as batch_op:
        batch_op.add_column(
            sa.Column(
                "reason",
                sa.Enum(
                    *_MOTIVOS,
                    name="discard_reason",
                    native_enum=False,
                    create_constraint=False,
                ),
            )
        )
        batch_op.create_check_constraint(
            "discard_reason", sa.column("reason").in_(_MOTIVOS)
        )
    conexion = op.get_bind()
    motivos = _motivos_del_historial(conexion)
    if not motivos:
        return
    for fila_id, clave in conexion.execute(
        sa.text("SELECT id, discarded_path_lower FROM discarded_files")
    ).all():
        motivo = motivos.get(clave)
        if motivo is not None:
            conexion.execute(
                sa.text("UPDATE discarded_files SET reason = :m WHERE id = :i"),
                {"m": motivo, "i": fila_id},
            )


def downgrade() -> None:
    with op.batch_alter_table("discarded_files") as batch_op:
        batch_op.drop_constraint("discard_reason", type_="check")
        batch_op.drop_column("reason")
