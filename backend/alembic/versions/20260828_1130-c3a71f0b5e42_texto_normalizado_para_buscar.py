import unicodedata
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "c3a71f0b5e42"
down_revision: str | None = "b7e4c92da158"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", value)
    without_marks = "".join(
        (char for char in decomposed if not unicodedata.combining(char))
    )
    cleaned = "".join(
        (char if char.isalnum() else " " for char in without_marks.casefold())
    )
    return " ".join(cleaned.split())


def upgrade() -> None:
    with op.batch_alter_table("albums") as batch:
        batch.add_column(
            sa.Column("title_norm", sa.String(500), nullable=False, server_default="")
        )
    with op.batch_alter_table("tracks") as batch:
        batch.add_column(
            sa.Column("title_norm", sa.String(500), nullable=False, server_default="")
        )
    with op.batch_alter_table("files") as batch:
        batch.add_column(
            sa.Column("tag_search", sa.String(1000), nullable=False, server_default="")
        )
    op.create_index("ix_albums_title_norm", "albums", ["title_norm"])
    op.create_index("ix_tracks_title_norm", "tracks", ["title_norm"])
    op.create_index("ix_files_tag_search", "files", ["tag_search"])
    _backfill()


def _backfill() -> None:
    conexion = op.get_bind()
    for tabla, origen in (("albums", "title"), ("tracks", "title")):
        filas = conexion.execute(
            sa.text(f"SELECT id, {origen} FROM {tabla}")
        ).fetchall()
        _write(conexion, tabla, "title_norm", [(f.id, _normalize(f[1])) for f in filas])
    filas = conexion.execute(
        sa.text("SELECT id, tag_artist, tag_title FROM files")
    ).fetchall()
    _write(
        conexion,
        "files",
        "tag_search",
        [
            (fila.id, _normalize(" ".join(filter(None, (fila[1], fila[2])))))
            for fila in filas
        ],
    )


def _write(
    conexion: sa.Connection, tabla: str, columna: str, valores: list[tuple[int, str]]
) -> None:
    utiles = [
        {"id": identificador, "valor": valor}
        for identificador, valor in valores
        if valor
    ]
    if not utiles:
        return
    conexion.execute(
        sa.text(f"UPDATE {tabla} SET {columna} = :valor WHERE id = :id"), utiles
    )


def downgrade() -> None:
    op.drop_index("ix_files_tag_search", table_name="files")
    op.drop_index("ix_tracks_title_norm", table_name="tracks")
    op.drop_index("ix_albums_title_norm", table_name="albums")
    with op.batch_alter_table("files") as batch:
        batch.drop_column("tag_search")
    with op.batch_alter_table("tracks") as batch:
        batch.drop_column("title_norm")
    with op.batch_alter_table("albums") as batch:
        batch.drop_column("title_norm")
