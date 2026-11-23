from __future__ import annotations
from typing import Any
from sqlalchemy import ColumnElement, and_, case, func, literal, or_, true
from app.services.normalizacion import normalize_title


def search_words(q: str) -> list[str]:
    return normalize_title(q).split()


def every_word_in(words: list[str], *columns: Any) -> ColumnElement[bool]:
    if not words:
        return true()
    return and_(
        *(
            or_(*((literal(" ") + column).contains(f" {word}") for column in columns))
            for word in words
        )
    )


def matches_first(words: list[str], column: Any) -> ColumnElement[int]:
    return case((every_word_in(words, column), 0), else_=1)


OTHER_INITIAL = "#"
INITIAL_PATTERN = "^[A-Za-z#]$"


def initial_is(initial: str | None, column: Any) -> ColumnElement[bool]:
    if initial is None:
        return true()
    primera = _first_letter(column)
    if initial == OTHER_INITIAL:
        return ~primera.between("a", "z")
    return primera == initial.lower()


def initial_of(column: Any) -> ColumnElement[str]:
    primera = _first_letter(column)
    return case((primera.between("a", "z"), primera), else_=literal(OTHER_INITIAL))


def _first_letter(column: Any) -> ColumnElement[str]:
    return func.substr(func.coalesce(column, ""), 1, 1)
