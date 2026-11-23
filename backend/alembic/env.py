from __future__ import annotations
import sys
from pathlib import Path
from alembic import context
from alembic.operations import ops
from sqlalchemy import engine_from_config, pool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings
from app.core.registro import configure_logging, get_logger
from app.db import models
from app.db.base import Base
from app.db.comparacion import comparar_tipo

config = context.config
configure_logging()
settings = get_settings()
settings.ensure_db_directory()
config.set_main_option("sqlalchemy.url", settings.sync_database_url)
get_logger("Migrations").info("Database: %s", settings.database_path)
target_metadata = Base.metadata


def _is_check_constraint_op(operation: object) -> bool:
    if isinstance(operation, ops.CreateCheckConstraintOp):
        return True
    return (
        isinstance(operation, ops.DropConstraintOp)
        and getattr(operation, "constraint_type", None) == "check"
    )


def _strip_check_constraint_ops(container: object) -> None:
    kept = []
    for operation in container.ops:
        if _is_check_constraint_op(operation):
            continue
        if hasattr(operation, "ops"):
            _strip_check_constraint_ops(operation)
            if not operation.ops:
                continue
        kept.append(operation)
    container.ops = kept


def process_revision_directives(_context, _revision, directives) -> None:
    for directive in directives:
        _strip_check_constraint_ops(directive.upgrade_ops)
        _strip_check_constraint_ops(directive.downgrade_ops)


def run_migrations_offline() -> None:
    context.configure(
        url=settings.sync_database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        compare_type=comparar_tipo,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
            compare_type=comparar_tipo,
            compare_server_default=True,
            process_revision_directives=process_revision_directives,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
