from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "f7b3d5e9a142"
down_revision: str | Sequence[str] | None = "e2a6c9d4f318"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_DUDAS = ("other_version", "ends_early")


def upgrade() -> None:
    with op.batch_alter_table("lyrics") as batch_op:
        batch_op.add_column(sa.Column("lrclib_duration_s", sa.Float()))
        batch_op.add_column(
            sa.Column(
                "version_doubt",
                sa.Enum(
                    *_DUDAS,
                    name="version_doubt",
                    native_enum=False,
                    create_constraint=False,
                ),
            )
        )
        batch_op.create_check_constraint(
            "version_doubt", sa.column("version_doubt").in_(_DUDAS)
        )


def downgrade() -> None:
    with op.batch_alter_table("lyrics") as batch_op:
        batch_op.drop_constraint("version_doubt", type_="check")
        batch_op.drop_column("version_doubt")
        batch_op.drop_column("lrclib_duration_s")
