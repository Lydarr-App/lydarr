from __future__ import annotations
import asyncio
import contextlib
import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.clients.lidarr import (
    LidarrAuthError,
    LidarrClient,
    LidarrError,
    LidarrUnavailable,
)
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings, path_problem
from app.db.enums import CatalogStatus, FileStatus, WriteAudioTags
from app.db.models import File, LidarrConfig
from app.services import presencia
from app.services.lidarr_config import current as lidarr_config
from app.services.lidarr_config import root_folders as lidarr_config_rows
from app.services.rutas import (
    PathValidationError,
    is_under,
    local_roots,
    path_key,
    root_unavailable,
    translate_from_lidarr,
    validate_within_root,
)

log = get_logger("LidarrReview")
LRC_EXTENSION = "lrc"


class Verdict(StrEnum):
    OK = "ok"
    ATTENTION = "attention"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Check:
    key: str
    verdict: Verdict
    summary: str
    detail: str
    fixable: bool
    current: str | None = None
    notify: bool = False
    if_left: str | None = None


async def _sin_etiqueta_de_artista(session: AsyncSession) -> int:
    total = await session.scalar(
        select(func.count())
        .select_from(File)
        .where(
            File.status == FileStatus.PRESENT,
            File.catalog_status == CatalogStatus.CATALOGED,
            File.tag_artist.is_(None),
        )
    )
    return total or 0


_SIN_LEER = "Lidarr's settings have not been read yet."
_SYNC = "“All files; keep in sync with MusicBrainz”"


def _desconocida(key: str, summary: str) -> Check:
    return Check(
        key=key,
        verdict=Verdict.UNKNOWN,
        summary=summary,
        detail=_SIN_LEER,
        fixable=False,
    )


def _revisa_extensiones(espejo) -> Check:
    if espejo is None:
        return _desconocida(
            "extra_file_extensions", "Cannot tell whether Lidarr imports .lrc files"
        )
    crudas = espejo.extra_file_extensions or ""
    presentes = {
        parte.strip().lstrip(".").lower()
        for parte in crudas.split(",")
        if parte.strip()
    }
    if LRC_EXTENSION not in presentes:
        return Check(
            key="extra_file_extensions",
            verdict=Verdict.OK,
            summary="Lidarr does not import .lrc files from downloads",
            detail="Your lyrics are never overwritten by a download.",
            fixable=False,
            current=crudas or None,
        )
    return Check(
        key="extra_file_extensions",
        verdict=Verdict.ATTENTION,
        summary="Lidarr imports .lrc files from downloads",
        detail="A download's .lrc replaces yours, even one you edited. Lydarr prefers `lrc` out of Lidarr's extra file extensions, and can remove it.",
        fixable=True,
        current=crudas or None,
        notify=True,
        if_left="A downloaded .lrc overwrites the one Lydarr wrote.",
    )


def _revisa_papelera(espejo) -> Check:
    if espejo is None:
        return _desconocida(
            "recycle_bin", "Cannot tell whether Lidarr has a recycle bin"
        )
    if espejo.recycle_bin_source:
        return Check(
            key="recycle_bin",
            verdict=Verdict.OK,
            summary="Lidarr has a recycle bin",
            detail="Deleted albums go there with their lyric files.",
            fixable=False,
            current=espejo.recycle_bin_source,
        )
    return Check(
        key="recycle_bin",
        verdict=Verdict.ATTENTION,
        summary="Lidarr has no recycle bin",
        detail="Lydarr does not need it: your lyrics are kept in its database. Your audio files do. Lydarr prefers one, and can set it. In Lidarr: Settings → Media Management → Recycling Bin.",
        fixable=True,
        notify=True,
        if_left="Whatever Lidarr deletes is gone for good: an album you delete, and the old file when Lidarr upgrades it.",
    )


def _revisa_carpetas_vacias(espejo) -> Check:
    if espejo is None:
        return _desconocida(
            "delete_empty_folders", "Cannot tell who cleans up empty folders"
        )
    if espejo.delete_empty_folders:
        return Check(
            key="delete_empty_folders",
            verdict=Verdict.OK,
            summary="Lidarr removes empty folders",
            detail="Nothing to do.",
            fixable=False,
            current="on",
        )
    return Check(
        key="delete_empty_folders",
        verdict=Verdict.ATTENTION,
        summary="Lidarr keeps empty folders",
        detail="Lydarr prefers Lidarr to remove them, and can turn it on. In Lidarr: Settings → Media Management → Delete empty folders.",
        fixable=True,
        current="off",
        if_left="Empty folders stay; Lydarr lists them under Empty folders for you.",
    )


def _revisa_etiquetas(espejo, sin_artista: int) -> Check:
    if espejo is None:
        return _desconocida("write_audio_tags", "Cannot tell how Lidarr writes tags")
    actual = espejo.write_audio_tags
    actual_txt = str(actual) if actual else None
    donde = "In Lidarr: Settings → Metadata → Tag Audio Files with Metadata. It also rewrites tags you edited by hand, so it is your call."
    arreglable = actual != WriteAudioTags.SYNC
    if sin_artista > 0:
        return Check(
            key="write_audio_tags",
            verdict=Verdict.ATTENTION,
            summary=f"{sin_artista} catalogued files have no artist tag, so their lyrics cannot be matched",
            detail="Lidarr already keeps tags in sync, so this setting is not the cause. Check the files themselves."
            if actual == WriteAudioTags.SYNC
            else f"Lydarr prefers {_SYNC}. {donde}",
            fixable=arreglable,
            current=actual_txt,
            notify=True,
            if_left=f"Those {sin_artista} files get no lyrics.",
        )
    if actual == WriteAudioTags.SYNC:
        return Check(
            key="write_audio_tags",
            verdict=Verdict.OK,
            summary="Lidarr keeps tags in sync with MusicBrainz",
            detail="Every file has the artist Lydarr needs.",
            fixable=False,
            current=actual_txt,
        )
    return Check(
        key="write_audio_tags",
        verdict=Verdict.ATTENTION,
        summary="Lidarr does not keep tags in sync",
        detail=f"Lyric matching reads the artist from the file, and falls back to Lidarr's. Lydarr prefers {_SYNC}. {donde}",
        fixable=True,
        current=actual_txt,
        if_left="Compilation tracks with no artist tag get no lyrics.",
    )


def _revisa_borrado_de_etiquetas(espejo) -> Check:
    if espejo is None or espejo.scrub_audio_tags is None:
        return _desconocida(
            "scrub_audio_tags", "Cannot tell whether Lidarr scrubs existing tags"
        )
    if not espejo.scrub_audio_tags:
        return Check(
            key="scrub_audio_tags",
            verdict=Verdict.OK,
            summary="Lidarr keeps the tags it does not write",
            detail="The lyric inside your files survives a retag.",
            fixable=False,
            current="off",
        )
    return Check(
        key="scrub_audio_tags",
        verdict=Verdict.ATTENTION,
        summary="Lidarr removes every tag when it retags a file",
        detail="That includes the lyric inside the file. Lydarr prefers it off, and can turn it off; no file is changed by doing so. In Lidarr: Settings → Metadata → Scrub Existing Tags.",
        fixable=True,
        current="on",
        notify=get_app_settings().embedded_lyrics == "replace",
        if_left="Every retag removes the lyric Lydarr puts inside your files.",
    )


async def review(session: AsyncSession) -> list[Check]:
    return await review_of(session, await lidarr_config())


async def review_of(session: AsyncSession, espejo: LidarrConfig | None) -> list[Check]:
    sin_artista = await _sin_etiqueta_de_artista(session)
    return [
        _revisa_papelera(espejo),
        _revisa_extensiones(espejo),
        _revisa_borrado_de_etiquetas(espejo),
        _revisa_etiquetas(espejo, sin_artista),
        _revisa_carpetas_vacias(espejo),
    ]


def _tapa_los_descartes(candidata: str) -> str | None:
    from app.services.reciclaje import recycle_roots

    techos = {path_key(candidata), path_key(translate_from_lidarr(candidata))}
    for bandeja in recycle_roots():
        clave = path_key(bandeja)
        if any((is_under(clave, techo) for techo in techos)):
            return str(bandeja)
    return None


class FixError(Exception):
    pass


async def fix_extra_extensions(client: LidarrClient) -> str:
    actual = await client.get_media_management_config()
    crudas = actual.extra_file_extensions or ""
    partes = [parte.strip() for parte in crudas.split(",") if parte.strip()]
    quedan = [parte for parte in partes if parte.lstrip(".").lower() != LRC_EXTENSION]
    if len(quedan) == len(partes):
        log.info("Lidarr does not import .lrc files, nothing to change")
        return crudas
    nueva = ",".join(quedan)
    quedo = await client.update_media_management_config({"extraFileExtensions": nueva})
    log.info("Lidarr extra file extensions set to %r", quedo.extra_file_extensions)
    return quedo.extra_file_extensions or ""


async def fix_scrub_audio_tags(client: LidarrClient) -> None:
    await client.disable_scrub_audio_tags()
    log.info("Lidarr no longer scrubs existing tags")


async def fix_write_audio_tags(client: LidarrClient) -> None:
    await client.sync_audio_tags()
    log.info("Lidarr now keeps tags in sync with MusicBrainz")


async def fix_delete_empty_folders(client: LidarrClient) -> None:
    actual = await client.get_media_management_config()
    if actual.delete_empty_folders:
        log.info("Lidarr already removes empty folders, nothing to change")
        return
    quedo = await client.update_media_management_config({"deleteEmptyFolders": True})
    if not quedo.delete_empty_folders:
        raise FixError("Lidarr did not keep the change. Nothing was changed.")
    log.info("Lidarr now removes empty folders")


async def fix_recycle_bin(client: LidarrClient, path: str) -> str:
    limpia = path.strip()
    problema = path_problem(limpia, "recycle bin path")
    if problema is not None:
        raise FixError(f"{problema} Nothing was changed.")
    dentro = _tapa_los_descartes(limpia)
    if dentro is not None:
        raise FixError(
            f"That would put Lydarr's recycle bin ({dentro}) inside Lidarr's recycle bin. Lidarr empties its own bin on a timer, so the audio files you set aside would be deleted for good — and an audio file does not come back from any database. Pick a folder outside your library. Nothing was changed."
        )
    raiz, creadas = await _crea_en_una_raiz(limpia)
    fuera = (
        ""
        if raiz
        else " It is outside the Lidarr root folders Lydarr can see, so Lydarr cannot create it: create it on Lidarr's side."
    )
    try:
        try:
            quedo = await client.update_media_management_config({"recycleBin": limpia})
        except LidarrError as error:
            if isinstance(error, LidarrUnavailable | LidarrAuthError):
                raise
            raise FixError(
                f"{error}{fuera} Create it first, make sure Lidarr can write to it, and try again. Nothing was changed."
            ) from error
        if not quedo.recycle_bin_source:
            raise FixError(
                f"Lidarr did not keep {limpia!r}. It usually means the folder does not exist as Lidarr sees it — check the path in Lidarr's own settings.{fuera}"
            )
        if quedo.recycle_bin is None:
            raise FixError(
                f"Lidarr reports {quedo.recycle_bin_source!r} as its recycle bin, and Lydarr cannot use that path. Check it in Lidarr's own settings."
            )
    except BaseException:
        await asyncio.to_thread(_deshace, creadas)
        raise
    log.info("Lidarr recycle bin set to %r", quedo.recycle_bin_source)
    return quedo.recycle_bin_source


async def _crea_en_una_raiz(ruta_lidarr: str) -> tuple[str | None, list[Path]]:
    clave = path_key(ruta_lidarr)
    techos = {path_key(raiz) for raiz in local_roots()}
    filas = [
        fila
        for fila in await lidarr_config_rows()
        if fila.path
        and path_key(fila.path) in techos
        and is_under(clave, path_key(fila.source_path))
    ]
    if not filas:
        return (None, [])
    fila = max(filas, key=lambda f: len(f.source_path))
    assert fila.path is not None
    if clave == path_key(fila.source_path):
        raise FixError(
            f"{ruta_lidarr} is one of Lidarr's root folders. The recycle bin has to be a folder of its own: Lidarr would move deleted files into your library. Nothing was changed."
        )
    local = translate_from_lidarr(ruta_lidarr, pairs=((fila.source_path, fila.path),))
    return (fila.path, await asyncio.to_thread(_crea, local, fila.path))


def _crea(local: str, raiz: str) -> list[Path]:
    caida = root_unavailable(raiz)
    if caida is not None:
        raise FixError(f"{caida} Nothing was changed.")
    try:
        validate_within_root(local, root=raiz)
    except PathValidationError as error:
        raise FixError(f"{error}. Nothing was changed.") from error
    destino = Path(local)
    hay = presencia.presence(destino)
    if hay is presencia.Presence.UNKNOWN:
        raise FixError(f"{local} cannot be read. Nothing was changed.")
    if hay is presencia.Presence.DIR:
        return []
    if hay is not presencia.Presence.ABSENT:
        raise FixError(f"{local} exists and is not a folder. Nothing was changed.")
    faltan: list[Path] = []
    actual = destino
    while (hay := presencia.presence(actual)) is presencia.Presence.ABSENT:
        faltan.append(actual)
        actual = actual.parent
    if hay is presencia.Presence.UNKNOWN:
        raise FixError(f"{actual} cannot be read. Nothing was changed.")
    dueno = os.stat(raiz)
    creadas: list[Path] = []
    try:
        for carpeta in reversed(faltan):
            carpeta.mkdir()
            creadas.append(carpeta)
            if carpeta.is_symlink():
                raise PathValidationError(f"{carpeta} turned into a link")
            validate_within_root(carpeta, root=raiz)
            os.chmod(carpeta, dueno.st_mode & 4095)
            with contextlib.suppress(PermissionError):
                os.chown(carpeta, dueno.st_uid, dueno.st_gid)
    except (OSError, PathValidationError) as error:
        _deshace(creadas)
        raise FixError(
            f"Lydarr could not create {local}: {error}. Nothing was changed."
        ) from error
    log.info("Created Lidarr's recycle bin at %r", local)
    return creadas


def _deshace(creadas: list[Path]) -> None:
    for carpeta in reversed(creadas):
        with contextlib.suppress(OSError):
            carpeta.rmdir()


MESSAGE_LIDARR_REVIEW = "lidarr_setup_incomplete"


async def report(session: AsyncSession, *, detection: bool = True) -> int:
    from app.db.enums import MessageLevel
    from app.services.mensajes import clear_message, message_detail, raise_message

    revisiones = await review(session)
    pendientes = [item for item in revisiones if item.notify]
    if not pendientes:
        await clear_message(session, MESSAGE_LIDARR_REVIEW)
        return 0
    if not detection:
        antes = await message_detail(session, MESSAGE_LIDARR_REVIEW) or {}
        detection = bool(
            {item.key for item in pendientes} - set(antes.get("checks") or ())
        )
    await raise_message(
        session,
        MESSAGE_LIDARR_REVIEW,
        level=MessageLevel.INFO,
        detail={
            "count": len(pendientes),
            "checks": [item.key for item in pendientes],
            "first": pendientes[0].summary,
        },
        detection=detection,
    )
    log.info(
        "Lidarr setup review: %d of %d checks need attention (%s)",
        len(pendientes),
        len(revisiones),
        ", ".join((item.key for item in pendientes)),
    )
    return len(pendientes)
