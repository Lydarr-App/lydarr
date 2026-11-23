from __future__ import annotations
from collections.abc import Callable, Iterable
from typing import Any


def sorted_unknown_last[T](
    items: Iterable[T],
    key: Callable[[T], Any],
    *,
    desc: bool,
    tiebreak: Callable[[T], Any],
) -> list[T]:
    base = sorted(items, key=tiebreak)
    conocidos = [item for item in base if key(item) is not None]
    desconocidos = [item for item in base if key(item) is None]
    conocidos.sort(key=key, reverse=desc)
    return conocidos + desconocidos
