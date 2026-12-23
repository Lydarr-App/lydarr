from __future__ import annotations
from collections import Counter
from datetime import timedelta
from typing import Annotated, Any
from fastapi import APIRouter, Query
from sqlalchemy import Integer, and_, cast, func, select
from app.api.deps import MAX_DAYS, Session
from app.api.v1.cobertura import map_row_key
from app.api.v1.cobertura_biblioteca import COVERAGE_PAGE_MAX
from app.db.base import utcnow
from app.db.enums import FileStatus
from app.db.models import Album, Artist, File, QualityChange, Track
from app.services import audio as servicio_audio
from app.services.audio import Quality, classify_bitrate, classify_quality
from app.services.cambios_calidad import arrived_at, is_upgrade
from app.services.mundos import World, world_of

router = APIRouter(tags=["coverage"])
_TOP_ARTISTAS = 5


@router.get("/coverage/quality-details", summary="Profile cutoff and worth replacing")
async def coverage_quality_details(session: Session) -> dict[str, Any]:
    return {
        "cutoff": await _corte(session),
        "worth_replacing_top": await _top_por_reemplazar(session),
    }


async def _corte(session: Session) -> dict[str, int]:
    vigilada = and_(Artist.monitored.is_(True), Album.monitored.is_(True))
    total, vigiladas = (
        await session.execute(
            select(func.count(), func.sum(cast(vigilada, Integer)))
            .select_from(Track)
            .join(Album, Track.album_id == Album.id)
            .join(Artist, Album.artist_id == Artist.id)
            .where(
                Track.in_catalog.is_(True),
                Track.has_file.is_(True),
                Track.lidarr_cutoff_unmet.is_(True),
            )
        )
    ).one()
    total = int(total or 0)
    vigiladas = int(vigiladas or 0)
    return {
        "below_cutoff": total,
        "lidarr_will_upgrade": vigiladas,
        "not_followed": total - vigiladas,
    }


async def _top_por_reemplazar(session: Session) -> dict[str, list[dict[str, Any]]]:
    suelo_mas_bajo = servicio_audio.BITRATE_TIERS[-1]
    filas = await session.execute(
        select(
            File.path,
            File.catalog_status,
            File.codec,
            File.bit_depth,
            File.bitrate,
            File.tag_artist,
            Artist.name,
        )
        .select_from(File)
        .outerjoin(Track, File.track_id == Track.id)
        .outerjoin(Album, Track.album_id == Album.id)
        .outerjoin(Artist, Album.artist_id == Artist.id)
        .where(File.status == FileStatus.PRESENT)
    )
    cuentas: dict[World, dict[str, list[int]]] = {World.LIDARR: {}, World.OWN: {}}
    for ruta, catalogo, codec, profundidad, bitrate, etiqueta, de_lidarr in filas:
        mundo = world_of(ruta, catalogo)
        if mundo not in cuentas:
            continue
        nombre = de_lidarr if mundo is World.LIDARR else etiqueta
        if not nombre:
            continue
        clase, _alta = classify_quality(codec, profundidad)
        por_reemplazar = (
            clase is Quality.LOSSY and classify_bitrate(bitrate) == suelo_mas_bajo
        )
        par = cuentas[mundo].setdefault(nombre, [0, 0])
        par[0] += 1
        par[1] += int(por_reemplazar)
    salida: dict[str, list[dict[str, Any]]] = {}
    for mundo, por_artista in cuentas.items():
        items = [
            {
                "artist": nombre,
                "files": archivos,
                "worth_replacing": malos,
                "pct": round(100 * malos / archivos, 1),
            }
            for nombre, (archivos, malos) in por_artista.items()
            if malos
        ]
        items.sort(key=lambda i: (-i["pct"], -i["worth_replacing"], i["artist"]))
        salida[mundo.value] = items[:_TOP_ARTISTAS]
    return salida


def _calidad(change: QualityChange, lado: str) -> dict[str, Any]:
    codec = getattr(change, f"{lado}_codec")
    profundidad = getattr(change, f"{lado}_bit_depth")
    clase, _alta = classify_quality(codec, profundidad)
    sin_perdida = clase is Quality.LOSSLESS
    return {
        "codec": codec,
        "quality": clase.value,
        "bit_depth": profundidad if sin_perdida else None,
        "sample_rate": getattr(change, f"{lado}_sample_rate"),
        "bitrate_floor_kbps": None
        if sin_perdida
        else classify_bitrate(getattr(change, f"{lado}_bitrate")),
    }


@router.get("/coverage/upgrades", summary="Quality upgrades over a period")
async def coverage_upgrades(
    session: Session,
    days: Annotated[int | None, Query(ge=1, le=MAX_DAYS)] = None,
    limit: Annotated[int, Query(ge=1, le=COVERAGE_PAGE_MAX)] = COVERAGE_PAGE_MAX,
) -> dict[str, Any]:
    filas = await session.execute(
        select(
            QualityChange,
            File.path,
            File.catalog_status,
            File.tag_artist,
            File.tag_title,
            Track.lidarr_date_added,
            Track.title,
            Album.id,
            Album.title,
            Artist.name,
        )
        .join(File, QualityChange.file_id == File.id)
        .outerjoin(Track, File.track_id == Track.id)
        .outerjoin(Album, Track.album_id == Album.id)
        .outerjoin(Artist, Album.artist_id == Artist.id)
    )
    desde_cuando = await session.scalar(select(func.min(QualityChange.detected_at)))
    limite = utcnow() - timedelta(days=days) if days else None
    albumes: dict[int, dict[str, Any]] = {}
    pistas: list[dict[str, Any]] = []
    sueltos = 0
    for (
        cambio,
        ruta,
        catalogo,
        etiqueta_artista,
        etiqueta_titulo,
        importado,
        titulo_pista,
        album_id,
        album,
        artista,
    ) in filas:
        if not is_upgrade(cambio):
            continue
        mundo = world_of(ruta, catalogo)
        cuando = arrived_at(cambio, mundo, importado)
        if limite and cuando < limite:
            continue
        antes, despues = (_calidad(cambio, "old"), _calidad(cambio, "new"))
        if mundo is World.LOOSE or (mundo is World.LIDARR and album_id is None):
            sueltos += 1
        elif mundo is World.LIDARR:
            grupo = albumes.setdefault(
                album_id,
                {
                    "album_id": album_id,
                    "album": album,
                    "artist": artista,
                    "tracks": 0,
                    "when": cuando,
                    "_pares": Counter(),
                },
            )
            grupo["tracks"] += 1
            grupo["when"] = max(grupo["when"], cuando)
            clave = (tuple(antes.items()), tuple(despues.items()))
            grupo["_pares"][clave] += 1
        else:
            pistas.append(
                {
                    "file_id": cambio.file_id,
                    "title": titulo_pista or etiqueta_titulo,
                    "artist": artista or etiqueta_artista,
                    "from": antes,
                    "to": despues,
                    "when": cuando,
                }
            )
    lista_albumes = []
    for grupo in albumes.values():
        (antes, despues), _veces = grupo.pop("_pares").most_common(1)[0]
        lista_albumes.append(
            {
                **grupo,
                "from": dict(antes),
                "to": dict(despues),
                "mixed": _veces < grupo["tracks"],
            }
        )
    lista_albumes.sort(key=lambda i: i["when"], reverse=True)
    pistas.sort(key=lambda i: i["when"], reverse=True)
    return {
        "since": desde_cuando,
        "days": days,
        "files_upgraded": sum((g["tracks"] for g in lista_albumes))
        + len(pistas)
        + sueltos,
        "loose": sueltos,
        "by_world": {
            World.LIDARR.value: {
                "albums": len(lista_albumes),
                "tracks": sum((g["tracks"] for g in lista_albumes)),
                "items": lista_albumes[:limit],
            },
            World.OWN.value: {"tracks": len(pistas), "items": pistas[:limit]},
        },
    }


@router.get("/coverage/quality-cell", summary="Files in one cell of the quality map")
async def coverage_quality_cell(
    session: Session,
    row: Annotated[str, Query(min_length=1, max_length=40)],
    rate: Annotated[int, Query(ge=1, le=10000000)],
    offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
    limit: Annotated[int, Query(ge=1, le=COVERAGE_PAGE_MAX)] = 25,
) -> dict[str, Any]:
    filas = await session.execute(
        select(
            File.id,
            File.path,
            File.catalog_status,
            File.codec,
            File.bit_depth,
            File.bitrate,
            File.tag_title,
            File.tag_artist,
            File.tag_album,
            Track.title,
            Album.title,
            Artist.name,
        )
        .select_from(File)
        .outerjoin(Track, File.track_id == Track.id)
        .outerjoin(Album, Track.album_id == Album.id)
        .outerjoin(Artist, Album.artist_id == Artist.id)
        .where(File.status == FileStatus.PRESENT, File.sample_rate == rate)
    )
    items = []
    for (
        file_id,
        ruta,
        catalogo,
        codec,
        profundidad,
        bitrate,
        etiqueta_titulo,
        etiqueta_artista,
        etiqueta_album,
        titulo,
        album,
        artista,
    ) in filas:
        mundo = world_of(ruta, catalogo)
        if mundo is World.LOOSE:
            continue
        clase, _alta = classify_quality(codec, profundidad)
        if map_row_key(clase, codec, profundidad, bitrate) != row:
            continue
        items.append(
            {
                "file_id": file_id,
                "world": mundo.value,
                "track": titulo or etiqueta_titulo,
                "artist": artista or etiqueta_artista,
                "album": album or etiqueta_album,
                "path": ruta,
            }
        )
    items.sort(
        key=lambda i: (
            (i["artist"] or "").casefold(),
            (i["album"] or "").casefold(),
            i["path"].casefold(),
        )
    )
    return {
        "total": len(items),
        "offset": offset,
        "items": items[offset : offset + limit],
    }
