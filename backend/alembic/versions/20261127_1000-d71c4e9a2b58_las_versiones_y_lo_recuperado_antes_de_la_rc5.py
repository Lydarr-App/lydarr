import json
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "d71c4e9a2b58"
down_revision: str | Sequence[str] | None = "b5e2d8a4c731"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_TERMINA_ANTES = "ends_early"
_PASA_DEL_FINAL = "exceeds_duration"


def _reparar_lo_recuperado(conexion: sa.Connection) -> None:
    filas = conexion.execute(
        sa.text(
            "SELECT fl.id, fl.duration_gap_s, l.id, l.duration_s, f.duration_s FROM file_lyrics fl JOIN lyrics l ON l.id = fl.lyrics_id JOIN files f ON f.id = fl.file_id WHERE l.source = 'manual' AND l.provenance_doubt IS NULL AND fl.duration_gap_s IS NOT NULL AND f.duration_s IS NOT NULL"
        )
    ).all()
    for vinculo, desfase, letra, dura_letra, dura_audio in filas:
        diferencia = dura_letra - dura_audio
        if abs(diferencia) > 0.5 or abs(desfase - diferencia) < 0.15:
            continue
        motivo = _TERMINA_ANTES if desfase < 0 else _PASA_DEL_FINAL
        conexion.execute(
            sa.text("UPDATE lyrics SET provenance_doubt = :duda WHERE id = :id"),
            {"duda": json.dumps([motivo]), "id": letra},
        )
        conexion.execute(
            sa.text("UPDATE file_lyrics SET duration_gap_s = NULL WHERE id = :id"),
            {"id": vinculo},
        )


def upgrade() -> None:
    op.create_table(
        "app_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("first_started_at", sa.DateTime(), nullable=False),
        sa.Column("last_started_at", sa.DateTime(), nullable=False),
        sa.Column("seen_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_versions")),
        sa.UniqueConstraint("version", name=op.f("uq_app_versions_version")),
    )
    _reparar_lo_recuperado(op.get_bind())


def downgrade() -> None:
    op.drop_table("app_versions")
