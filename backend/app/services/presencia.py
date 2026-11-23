from __future__ import annotations
import os
import stat
from enum import Enum

_AUSENCIA = (FileNotFoundError, NotADirectoryError)


class Presence(Enum):
    FILE = "file"
    DIR = "dir"
    OTHER = "other"
    ABSENT = "absent"
    UNKNOWN = "unknown"

    def __bool__(self) -> bool:
        raise TypeError("A Presence is not a truth value: compare it with a member")

    @property
    def exists(self) -> bool:
        if self is Presence.UNKNOWN:
            raise ValueError("Whether the path exists is not known")
        return self is not Presence.ABSENT


def presence(path: str | os.PathLike[str], *, follow_symlinks: bool = True) -> Presence:
    try:
        modo = os.stat(path, follow_symlinks=follow_symlinks).st_mode
    except _AUSENCIA:
        return Presence.ABSENT
    except (OSError, ValueError):
        return Presence.UNKNOWN
    if stat.S_ISREG(modo):
        return Presence.FILE
    if stat.S_ISDIR(modo):
        return Presence.DIR
    return Presence.OTHER


def _estricto(path: str | os.PathLike[str]) -> int | None:
    try:
        return os.stat(path).st_mode
    except _AUSENCIA:
        return None


def exists(path: str | os.PathLike[str]) -> bool:
    return _estricto(path) is not None


def is_file(path: str | os.PathLike[str]) -> bool:
    modo = _estricto(path)
    return modo is not None and stat.S_ISREG(modo)


def is_dir(path: str | os.PathLike[str]) -> bool:
    modo = _estricto(path)
    return modo is not None and stat.S_ISDIR(modo)
