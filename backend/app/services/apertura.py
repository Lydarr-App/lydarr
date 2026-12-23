from __future__ import annotations
import os
import stat
from app.services.rutas import PathValidationError, root_of, validate_within_root

_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


class NotOpenable(Exception):
    pass


class TooLarge(NotOpenable):
    def __init__(self, size: int) -> None:
        super().__init__(f"{size} bytes")
        self.size = size


def open_regular(
    ruta: str | os.PathLike[str],
    *,
    within_root: bool = False,
    root: str | None = None,
    max_bytes: int | None = None,
) -> int:
    fd = os.open(ruta, _FLAGS)
    try:
        datos = os.fstat(fd)
        if not stat.S_ISREG(datos.st_mode):
            raise NotOpenable("not a regular file")
        if max_bytes is not None and datos.st_size > max_bytes:
            raise TooLarge(datos.st_size)
        if within_root:
            techo = root if root is not None else root_of(ruta)
            try:
                validate_within_root(os.readlink(f"/proc/self/fd/{fd}"), root=techo)
            except PathValidationError as error:
                raise NotOpenable("outside its root") from error
    except BaseException:
        os.close(fd)
        raise
    return fd


__all__ = ["NotOpenable", "TooLarge", "open_regular"]
