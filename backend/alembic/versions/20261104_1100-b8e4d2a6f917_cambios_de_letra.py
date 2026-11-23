from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "b8e4d2a6f917"
down_revision: str | Sequence[str] | None = "a3d7f1c9e526"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_ESTADOS = (
    "synced",
    "plain",
    "instrumental",
    "possible_instrumental",
    "instrumental_confirmed",
    "not_found",
    "review",
    "medley",
    "resolved_via_work",
    "no_work",
    "work_without_lyrics",
    "work_ambiguous",
    "not_a_cover",
)
_FUENTES = ("lrclib", "manual", "manual_external", "import")


def _enum(valores: tuple[str, ...], nombre: str) -> sa.Enum:
    return sa.Enum(*valores, name=nombre, native_enum=False, create_constraint=True)


def upgrade() -> None:
    op.create_table(
        "lyric_changes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("lyrics_id", sa.Integer(), nullable=False),
        sa.Column("detected_at", sa.DateTime(), nullable=False),
        sa.Column(
            "old_status", _enum(_ESTADOS, "lyric_change_old_status"), nullable=False
        ),
        sa.Column(
            "new_status", _enum(_ESTADOS, "lyric_change_new_status"), nullable=False
        ),
        sa.Column(
            "old_source", _enum(_FUENTES, "lyric_change_old_source"), nullable=True
        ),
        sa.Column(
            "new_source", _enum(_FUENTES, "lyric_change_new_source"), nullable=True
        ),
        sa.Column("lrclib_server", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["lyrics_id"],
            ["lyrics.id"],
            name=op.f("fk_lyric_changes_lyrics_id_lyrics"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lyric_changes")),
    )
    with op.batch_alter_table("lyric_changes") as batch_op:
        batch_op.create_index("ix_lyric_changes_lyrics_id", ["lyrics_id"])
        batch_op.create_index("ix_lyric_changes_detected_at", ["detected_at"])


def downgrade() -> None:
    with op.batch_alter_table("lyric_changes") as batch_op:
        batch_op.drop_index("ix_lyric_changes_detected_at")
        batch_op.drop_index("ix_lyric_changes_lyrics_id")
    op.drop_table("lyric_changes")
