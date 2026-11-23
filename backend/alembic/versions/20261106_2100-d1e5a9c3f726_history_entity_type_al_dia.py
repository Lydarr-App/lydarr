from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
from app.db.base import NAMING_CONVENTION

revision: str = "d1e5a9c3f726"
down_revision: str | Sequence[str] | None = "b8e2d4f6a137"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_ANTES = ("artist", "album", "track", "file", "lyrics")
_NUEVOS = ("message", "root_folder")
_DESPUES = ("artist", "album", "message", "track", "file", "lyrics", "root_folder")


def _rehacer(tipos: Sequence[str]) -> None:
    with op.batch_alter_table(
        "history", schema=None, naming_convention=NAMING_CONVENTION
    ) as batch_op:
        batch_op.drop_constraint("ck_history_history_entity_type", type_="check")
        batch_op.create_check_constraint(
            "history_entity_type", sa.column("entity_type").in_(tipos)
        )


def upgrade() -> None:
    _rehacer(_DESPUES)


def downgrade() -> None:
    nombres = ", ".join((f"'{nombre}'" for nombre in _NUEVOS))
    op.execute(f"DELETE FROM history WHERE entity_type IN ({nombres})")
    _rehacer(_ANTES)
