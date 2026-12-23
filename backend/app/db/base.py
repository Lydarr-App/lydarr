from __future__ import annotations
import json
from collections.abc import Iterable
from datetime import UTC, datetime
from enum import Enum as PyEnum
from typing import Annotated, Any
from annotated_types import Interval
from sqlalchemy import ColumnElement, DateTime, Enum, MetaData, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
SQLITE_MAX_INT = 2**63 - 1
SQLITE_MIN_INT = -(2**63)
RowId = Annotated[int, Interval(ge=SQLITE_MIN_INT, le=SQLITE_MAX_INT)]


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def enum_column(enum_class: type[PyEnum], name: str) -> Enum:
    return Enum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        values_callable=lambda members: [member.value for member in members],
    )


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


def in_values(columna: Any, valores: Iterable[Any]) -> ColumnElement[bool]:
    lista = json.dumps(list(valores))
    abierta = func.json_each(lista).table_valued("value")
    return columna.in_(select(abierta.c.value))
