from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "d7a3e9c2f184"
down_revision: str | Sequence[str] | None = "c4f8a2e6d031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_FUENTES = ("manual", "musicbrainz")


def upgrade() -> None:
    op.create_table(
        "artist_aliases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("artist", sa.String(length=500), nullable=False),
        sa.Column("artist_norm", sa.String(length=500), nullable=False),
        sa.Column("alias", sa.String(length=500), nullable=False),
        sa.Column("alias_norm", sa.String(length=500), nullable=False),
        sa.Column(
            "source",
            sa.Enum(
                *_FUENTES,
                name="artist_alias_source",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_artist_aliases")),
        sa.UniqueConstraint(
            "artist_norm",
            "alias_norm",
            name=op.f("uq_artist_aliases_artist_norm_alias_norm"),
        ),
    )
    with op.batch_alter_table("artist_aliases") as batch_op:
        batch_op.create_index("ix_artist_aliases_artist_norm", ["artist_norm"])


def downgrade() -> None:
    with op.batch_alter_table("artist_aliases") as batch_op:
        batch_op.drop_index("ix_artist_aliases_artist_norm")
    op.drop_table("artist_aliases")
