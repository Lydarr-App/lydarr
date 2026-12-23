from __future__ import annotations
import json
import re
from functools import cache
from pathlib import Path
from typing import Any
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.db.base import utcnow
from app.db.enums import MessageLevel
from app.db.models import AppVersion, File, Task
from app.services.mensajes import clear_message, raise_message

log = get_logger("Versions")
MESSAGE_DATABASE_NEWER = "database_newer_than_app"
NOTES_PATH = Path(__file__).resolve().parent.parent / "release_notes.json"
_FORMA = re.compile("^(\\d+)\\.(\\d+)\\.(\\d+)(?:-(?:dev|rc)\\.?(\\d+))?$")


def version_key(version: str) -> tuple[int, int, int, int, int]:
    forma = _FORMA.fullmatch(version)
    if forma is None:
        raise ValueError(f"Not a Lydarr version: {version!r}")
    mayor, menor, parche, previa = forma.groups()
    if previa is None:
        return (int(mayor), int(menor), int(parche), 1, 0)
    return (int(mayor), int(menor), int(parche), 0, int(previa))


def _conocida(version: str) -> bool:
    return _FORMA.fullmatch(version) is not None


def release_of(version: str) -> str:
    return version.split("-", 1)[0]


@cache
def load_notes() -> tuple[dict[str, Any], ...]:
    datos = json.loads(NOTES_PATH.read_text(encoding="utf-8"))
    notas = []
    for entrada in datos:
        version = entrada["version"]
        if release_of(version) != version:
            raise ValueError(f"Release notes are for released versions: {version!r}")
        version_key(version)
        notas.append(
            {
                "version": version,
                "date": entrada.get("date"),
                "new": list(entrada.get("new", [])),
                "fixed": list(entrada.get("fixed", [])),
            }
        )
    return tuple(sorted(notas, key=lambda n: version_key(n["version"]), reverse=True))


_ESCANEO = "scan_library"


async def _base_en_uso(session: AsyncSession) -> bool:
    if await session.scalar(select(exists().where(File.id.is_not(None)))):
        return True
    return bool(
        await session.scalar(
            select(
                exists().where(
                    Task.name == _ESCANEO, Task.last_finished_at.is_not(None)
                )
            )
        )
    )


async def record_startup(session: AsyncSession, version: str) -> None:
    ahora = utcnow()
    filas = list(await session.scalars(select(AppVersion)))
    actual = next((f for f in filas if f.version == version), None)
    if actual is None:
        nueva_instalacion = not filas and (not await _base_en_uso(session))
        session.add(
            AppVersion(
                version=version,
                first_started_at=ahora,
                last_started_at=ahora,
                seen_at=ahora if nueva_instalacion else None,
            )
        )
        log.info("Lydarr %s started on this database for the first time", version)
    else:
        actual.last_started_at = ahora
    clave = version_key(version)
    desconocidas = [f.version for f in filas if not _conocida(f.version)]
    mas_nuevas = [
        f.version
        for f in filas
        if _conocida(f.version) and version_key(f.version) > clave
    ]
    if desconocidas or mas_nuevas:
        mas_nueva = (
            desconocidas[0] if desconocidas else max(mas_nuevas, key=version_key)
        )
        log.warning(
            "This database already ran Lydarr %s, newer than this %s",
            mas_nueva,
            version,
        )
        await raise_message(
            session,
            MESSAGE_DATABASE_NEWER,
            level=MessageLevel.ERROR,
            detail={"database": mas_nueva, "app": version},
        )
    else:
        await clear_message(session, MESSAGE_DATABASE_NEWER)


async def unseen_notes(session: AsyncSession, version: str) -> list[dict[str, Any]]:
    vistas = await session.scalars(
        select(AppVersion.version).where(AppVersion.seen_at.is_not(None))
    )
    claves = [version_key(release_of(v)) for v in vistas if _conocida(v)]
    desde = max(claves) if claves else None
    hasta = version_key(release_of(version))
    return [
        n
        for n in load_notes()
        if version_key(n["version"]) <= hasta
        and (desde is None or version_key(n["version"]) > desde)
    ]


def notes_of(version: str) -> dict[str, Any] | None:
    publicada = release_of(version)
    return next((n for n in load_notes() if n["version"] == publicada), None)


async def mark_seen(session: AsyncSession, version: str) -> None:
    fila = await session.scalar(select(AppVersion).where(AppVersion.version == version))
    ahora = utcnow()
    if fila is None:
        session.add(
            AppVersion(
                version=version,
                first_started_at=ahora,
                last_started_at=ahora,
                seen_at=ahora,
            )
        )
    elif fila.seen_at is None:
        fila.seen_at = ahora
