from __future__ import annotations
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "c3f8a2d61e47"
down_revision: str | Sequence[str] | None = "a7e1c5f30b92"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quality_changes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("file_id", sa.Integer(), nullable=False),
        sa.Column("old_file_id", sa.Integer(), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "same_path",
                "replaced",
                name="quality_change_kind",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("detected_at", sa.DateTime(), nullable=False),
        sa.Column("old_hash", sa.String(length=32), nullable=True),
        sa.Column("new_hash", sa.String(length=32), nullable=True),
        sa.Column("old_codec", sa.String(length=32), nullable=True),
        sa.Column("old_bitrate", sa.Integer(), nullable=True),
        sa.Column("old_sample_rate", sa.Integer(), nullable=True),
        sa.Column("old_bit_depth", sa.Integer(), nullable=True),
        sa.Column("new_codec", sa.String(length=32), nullable=True),
        sa.Column("new_bitrate", sa.Integer(), nullable=True),
        sa.Column("new_sample_rate", sa.Integer(), nullable=True),
        sa.Column("new_bit_depth", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["files.id"],
            name=op.f("fk_quality_changes_file_id_files"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["old_file_id"],
            ["files.id"],
            name=op.f("fk_quality_changes_old_file_id_files"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quality_changes")),
        sa.UniqueConstraint("old_file_id", name="quality_change_old_file"),
    )
    with op.batch_alter_table("quality_changes") as batch_op:
        batch_op.create_index("ix_quality_changes_file_id", ["file_id"])
        batch_op.create_index("ix_quality_changes_detected_at", ["detected_at"])
        batch_op.create_index(
            "quality_change_same_path",
            ["file_id", "old_hash", "new_hash"],
            unique=True,
            sqlite_where=sa.text("old_file_id IS NULL"),
        )
    op.execute(
        "\n        WITH lineas AS (\n            SELECT CAST(json_extract(detail, '$.old_file_id') AS INTEGER) AS old_id,\n                   entity_id AS new_id,\n                   json_extract(detail, '$.old_path') AS old_path,\n                   MIN(occurred_at) AS primera\n            FROM action_log\n            WHERE action = 'file_replaced'\n              AND json_valid(detail)\n              AND json_extract(detail, '$.old_file_id') IS NOT NULL\n            GROUP BY old_id\n        ),\n        pares AS (\n            SELECT o.id AS old_id, o.replaced_by_id AS new_id\n            FROM files o\n            WHERE o.status = 'replaced' AND o.replaced_by_id IS NOT NULL\n            UNION\n            SELECT l.old_id, l.new_id\n            FROM lineas l JOIN files o ON o.id = l.old_id\n            WHERE o.path = l.old_path\n              AND l.old_id NOT IN (\n                  SELECT id FROM files\n                  WHERE status = 'replaced' AND replaced_by_id IS NOT NULL\n              )\n        )\n        INSERT INTO quality_changes (\n            file_id, old_file_id, kind, detected_at, old_hash, new_hash,\n            old_codec, old_bitrate, old_sample_rate, old_bit_depth,\n            new_codec, new_bitrate, new_sample_rate, new_bit_depth,\n            created_at, updated_at\n        )\n        SELECT n.id, o.id, 'replaced',\n               COALESCE(l.primera, o.updated_at), o.audio_hash, n.audio_hash,\n               o.codec, o.bitrate, o.sample_rate, o.bit_depth,\n               n.codec, n.bitrate, n.sample_rate, n.bit_depth,\n               CURRENT_TIMESTAMP, CURRENT_TIMESTAMP\n        FROM pares p\n        JOIN files o ON o.id = p.old_id\n        JOIN files n ON n.id = p.new_id\n        LEFT JOIN lineas l ON l.old_id = o.id\n        "
    )


def downgrade() -> None:
    with op.batch_alter_table("quality_changes") as batch_op:
        batch_op.drop_index("quality_change_same_path")
        batch_op.drop_index("ix_quality_changes_detected_at")
        batch_op.drop_index("ix_quality_changes_file_id")
    op.drop_table("quality_changes")
