from __future__ import annotations
import asyncio
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Any
from fastapi import APIRouter, Query
from sqlalchemy import Integer, and_, case, cast, func, select
from app.api.deps import Session
from app.core.registro import get_logger, local_day
from app.core.settings_store import get_app_settings
from app.db.enums import CatalogStatus, FileStatus, coverage_bucket
from app.db.models import (
    Album,
    Artist,
    CoverageSnapshot,
    File,
    FileLyrics,
    Lyrics,
    Track,
)
from app.services import espacio
from app.services.cambios_calidad import upgrade_dates
from app.services.cambios_letra import lyric_upgrade_dates
from app.services.mundos import World, world_of
from app.services.rutas import is_own_root, local_roots, root_of

log = get_logger("Coverage")
router = APIRouter(tags=["coverage"])
COVERAGE_PAGE_MAX = 100


def _vigila() -> Any:
    return and_(Artist.monitored.is_(True), Album.monitored.is_(True))


@router.get("/coverage/library", summary="What the library is made of")
async def coverage_library(session: Session) -> dict[str, Any]:
    return {
        "completeness": await _completitud(session),
        "followed": await _vigilado(session),
        "by_genre": await _por_genero(session),
        "by_decade": await _por_decada(session),
        "imported_per_month": await _importados_por_mes(session),
        "since_previous": await _desde_la_foto_anterior(session),
    }


_FOTOS_EN_LA_SERIE = 7
_ALBUMES_CONTADOS_DISTINTO_HASTA = date(2026, 10, 20)


async def _desde_la_foto_anterior(session: Session) -> dict[str, Any] | None:
    fotos = list(
        (
            await session.scalars(
                select(CoverageSnapshot)
                .where(CoverageSnapshot.artist_id.is_(None))
                .order_by(CoverageSnapshot.captured_on.desc())
                .limit(_FOTOS_EN_LA_SERIE)
            )
        ).all()
    )[::-1]
    if len(fotos) < 2:
        return None
    mejoras = await upgrade_dates(session)
    mejoras_de_letra = await lyric_upgrade_dates(session)

    def hasta(dia: date, fechas: list[datetime] = mejoras) -> int:
        return sum((1 for fecha in fechas if local_day(fecha) <= dia))

    series = {
        "artists": [f.artists_total for f in fotos],
        "albums": [f.albums_total for f in fotos],
        "tracks_on_disk": [f.catalog_tracks_with_file for f in fotos],
        "quality_upgrades": [hasta(f.captured_on) for f in fotos],
        "lyric_upgrades": [hasta(f.captured_on, mejoras_de_letra) for f in fotos],
        "own_collection": [f.files_own for f in fotos],
    }
    anterior = fotos[-2].captured_on
    tarjetas = {}
    for nombre, serie in series.items():
        ahora, antes = (serie[-1], serie[-2])
        tarjetas[nombre] = {
            "now": ahora,
            "change": None if ahora is None or antes is None else ahora - antes,
            "series": serie,
        }
    for nombre in ("artists", "albums"):
        if anterior < _ALBUMES_CONTADOS_DISTINTO_HASTA <= fotos[-1].captured_on:
            tarjetas[nombre]["counted_differently_before"] = (
                _ALBUMES_CONTADOS_DISTINTO_HASTA.isoformat()
            )
    return {"against": anterior.isoformat(), "cards": tarjetas}


async def _completitud(session: Session) -> dict[str, int]:
    por_album = (
        select(
            Track.album_id.label("album_id"),
            func.count().label("pistas"),
            func.sum(cast(Track.has_file, Integer)).label("en_disco"),
        )
        .where(Track.in_catalog.is_(True))
        .group_by(Track.album_id)
        .subquery()
    )
    completo, a_medias, nada, total = (
        await session.execute(
            select(
                func.sum(
                    case((por_album.c.en_disco == por_album.c.pistas, 1), else_=0)
                ),
                func.sum(
                    case(
                        (
                            and_(
                                por_album.c.en_disco > 0,
                                por_album.c.en_disco < por_album.c.pistas,
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                func.sum(case((por_album.c.en_disco == 0, 1), else_=0)),
                func.count(),
            )
        )
    ).one()
    return {
        "albums": int(total or 0),
        "complete": int(completo or 0),
        "some_tracks": int(a_medias or 0),
        "none_yet": int(nada or 0),
    }


async def _vigilado(session: Session) -> dict[str, Any]:
    filas = await session.execute(
        select(
            Artist.monitored,
            Album.monitored,
            func.count(func.distinct(Album.id)),
            func.sum(cast(Track.has_file, Integer)),
        )
        .select_from(Track)
        .join(Album, Track.album_id == Album.id)
        .join(Artist, Album.artist_id == Artist.id)
        .where(Track.in_catalog.is_(True))
        .group_by(Artist.monitored, Album.monitored)
    )
    clase = {
        (True, True): "followed",
        (True, False): "album",
        (False, True): "artist",
        (False, False): "neither",
    }
    cuentas = {nombre: {"albums": 0, "tracks_on_disk": 0} for nombre in clase.values()}
    for artista, album, albumes, en_disco in filas:
        nombre = clase[bool(artista), bool(album)]
        cuentas[nombre]["albums"] += int(albumes or 0)
        cuentas[nombre]["tracks_on_disk"] += int(en_disco or 0)
    no_vigilado = {k: v for k, v in cuentas.items() if k != "followed"}
    return {
        "tracks_on_disk": sum((v["tracks_on_disk"] for v in cuentas.values())),
        "followed_tracks_on_disk": cuentas["followed"]["tracks_on_disk"],
        "not_followed": no_vigilado,
        "not_followed_albums": sum((v["albums"] for v in no_vigilado.values())),
    }


async def _por_genero(session: Session) -> dict[str, Any]:
    en_disco = dict(
        (
            await session.execute(
                select(Artist.id, func.sum(cast(Track.has_file, Integer)))
                .select_from(Track)
                .join(Album, Track.album_id == Album.id)
                .join(Artist, Album.artist_id == Artist.id)
                .where(Track.in_catalog.is_(True))
                .group_by(Artist.id)
            )
        ).all()
    )
    por_genero: dict[str, dict[str, int]] = {}
    sin_genero = 0
    artistas = await session.execute(
        select(Artist.id, Artist.genres).where(Artist.in_catalog.is_(True))
    )
    for artista_id, generos in artistas:
        principal = next(
            (g.strip() for g in generos or [] if isinstance(g, str) and g.strip()), None
        )
        if principal is None:
            sin_genero += 1
            continue
        fila = por_genero.setdefault(principal, {"artists": 0, "tracks_on_disk": 0})
        fila["artists"] += 1
        fila["tracks_on_disk"] += int(en_disco.get(artista_id) or 0)
    items = [{"genre": g, **v} for g, v in por_genero.items()]
    items.sort(key=lambda i: (-i["artists"], -i["tracks_on_disk"], i["genre"]))
    return {"items": items, "artists_without_genre": sin_genero}


async def _por_decada(session: Session) -> dict[str, Any]:
    por_decada: dict[int | None, dict[str, int]] = {}

    def fila(decada: int | None) -> dict[str, int]:
        return por_decada.setdefault(
            decada, {"albums": 0, "lidarr_tracks": 0, "own_tracks": 0}
        )

    lidarr = await session.execute(
        select(
            Album.release_date,
            func.count(func.distinct(Album.id)),
            func.sum(cast(Track.has_file, Integer)),
        )
        .select_from(Track)
        .join(Album, Track.album_id == Album.id)
        .where(Track.in_catalog.is_(True))
        .group_by(Album.id)
    )
    for fecha, albumes, en_disco in lidarr:
        destino = fila(fecha.year // 10 * 10 if fecha else None)
        destino["albums"] += int(albumes or 0)
        destino["lidarr_tracks"] += int(en_disco or 0)
    sin_leer = 0
    propios = await session.execute(
        select(File.path, File.catalog_status, File.tag_year, File.tag_year_read).where(
            File.status == FileStatus.PRESENT
        )
    )
    for ruta, catalogo, anio, leido in propios:
        if world_of(ruta, catalogo) is not World.OWN:
            continue
        if not leido:
            sin_leer += 1
            continue
        fila(anio // 10 * 10 if anio else None)["own_tracks"] += 1
    items = [
        {"decade": d, **v} for d, v in sorted(por_decada.items(), key=_decada_orden)
    ]
    return {"items": items, "own_year_not_read_yet": sin_leer}


def _decada_orden(par: tuple[int | None, dict[str, int]]) -> tuple[bool, int]:
    return (par[0] is None, par[0] or 0)


async def _importados_por_mes(session: Session) -> dict[str, Any]:
    mes = func.strftime("%Y-%m", Track.lidarr_date_added)
    filas = await session.execute(
        select(mes, Lyrics.status, func.count())
        .select_from(Track)
        .join(
            File,
            and_(
                File.track_id == Track.id,
                File.status == FileStatus.PRESENT,
                File.catalog_status == CatalogStatus.CATALOGED,
            ),
        )
        .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
        .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
        .where(Track.in_catalog.is_(True), Track.lidarr_date_added.is_not(None))
        .group_by(mes, Lyrics.status)
    )
    por_mes: dict[str, dict[str, int]] = {}
    for clave, estado, cuantos in filas:
        fila = por_mes.setdefault(
            clave, {"files": 0, "with_lyrics": 0, "instrumental": 0}
        )
        fila["files"] += cuantos
        cubo = coverage_bucket(estado)
        if cubo in ("synced", "plain"):
            fila["with_lyrics"] += cuantos
        elif cubo == "instrumental":
            fila["instrumental"] += cuantos
    return {"items": [{"month": m, **v} for m, v in sorted(por_mes.items())]}


@router.get("/coverage/not-followed", summary="Albums Lidarr does not follow")
async def coverage_not_followed(
    session: Session,
    offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
    limit: Annotated[int, Query(ge=1, le=COVERAGE_PAGE_MAX)] = 25,
) -> dict[str, Any]:
    no_vigilado = ~_vigila()
    base = (
        select(
            Album.id,
            Album.title,
            Artist.name,
            Artist.monitored,
            Album.monitored,
            func.sum(cast(Track.has_file, Integer)).label("en_disco"),
        )
        .select_from(Track)
        .join(Album, Track.album_id == Album.id)
        .join(Artist, Album.artist_id == Artist.id)
        .where(Track.in_catalog.is_(True), no_vigilado)
        .group_by(Album.id)
    )
    total = await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    filas = await session.execute(
        base.order_by(Artist.name, Album.title).offset(offset).limit(limit)
    )
    return {
        "total": total,
        "offset": offset,
        "items": [
            {
                "album_id": album_id,
                "album": titulo,
                "artist": artista,
                "not_monitored": "artist and album"
                if not artista_vigilado and (not album_vigilado)
                else "artist"
                if not artista_vigilado
                else "album",
                "tracks_on_disk": int(en_disco or 0),
            }
            for album_id, titulo, artista, artista_vigilado, album_vigilado, en_disco in filas
        ],
    }


@router.get("/coverage/disk-space", summary="Disk space of the library")
async def coverage_disk_space(session: Session) -> dict[str, Any]:
    plazo = get_app_settings().disk_space_timeout_s
    musica = await _musica_por_raiz(session)
    por_mundo = {
        "lidarr": sum((v for (propia, _r), v in musica.items() if not propia)),
        "own": sum((v for (propia, _r), v in musica.items() if propia)),
    }
    try:
        resultado = await asyncio.wait_for(espacio.disk_space(), timeout=plazo)
    except TimeoutError:
        log.warning("Measuring disk space took more than %s s; skipped", plazo)
        return {
            "timed_out": True,
            "disks": [],
            "unavailable": [],
            "audited": False,
            "music_by_world": por_mundo,
        }
    salida = asdict(resultado)
    for disco in salida["disks"]:
        rutas = {r["path"] for r in disco["roots"]}
        disco["music_lidarr"] = sum(
            (
                v
                for (propia, raiz), v in musica.items()
                if raiz in rutas and (not propia)
            )
        )
        disco["music_own"] = sum(
            (v for (propia, raiz), v in musica.items() if raiz in rutas and propia)
        )
    return {"timed_out": False, **salida, "music_by_world": por_mundo}


async def _musica_por_raiz(session: Session) -> dict[tuple[bool, str | None], int]:
    raices = local_roots()
    salida: dict[tuple[bool, str | None], int] = {}
    for ruta, tamano in await session.execute(
        select(File.path, File.size).where(File.status == FileStatus.PRESENT)
    ):
        raiz = root_of(ruta, roots=raices)
        clave = (is_own_root(ruta), raiz)
        salida[clave] = salida.get(clave, 0) + int(tamano or 0)
    return salida
