from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
from app.services.lrc import without_header

revision: str = "d4c8f2a6b913"
down_revision: str | Sequence[str] | None = "b7e1c4a9d352"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    con = op.get_bind()
    filas = con.execute(
        sa.text(
            "SELECT id, synced_content FROM lyrics WHERE synced_content IS NOT NULL"
        )
    ).all()
    for lyric_id, texto in filas:
        cuerpo = without_header(texto)
        if cuerpo == texto:
            continue
        con.execute(
            sa.text("UPDATE lyrics SET synced_content = :cuerpo WHERE id = :id"),
            {"cuerpo": cuerpo, "id": lyric_id},
        )
        con.execute(
            sa.text(
                "UPDATE file_lyrics SET pending_write = 1 WHERE lyrics_id = :id AND file_id IN (SELECT id FROM files WHERE status = 'present')"
            ),
            {"id": lyric_id},
        )


def downgrade() -> None:
    pass
