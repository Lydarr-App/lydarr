from __future__ import annotations
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any
from fastapi import APIRouter, Query
from sqlalchemy import Integer, and_, cast, func, select
from app.api.deps import Session, pct
from app.core.registro import local_day, local_midnight_utc, local_now
from app.core.settings_store import get_app_settings
from app.db.base import SQLITE_MAX_INT
from app.db.enums import (
    HUMAN_SOURCES,
    ActionType,
    CatalogStatus,
    FileStatus,
    LyricsSource,
    LyricsStatus,
    VersionDoubt,
    coverage_bucket,
    expects_lrc_file,
    needs_decision,
)
from app.db.models import (
    ActionLog,
    Album,
    Artist,
    CoverageSnapshot,
    File,
    FileLyrics,
    Lyrics,
    Track,
)
from app.services import audio as servicio_audio
from app.services import carpetas_vacias, formatos
from app.services.audio import (
    Quality,
    classify_bitrate,
    classify_quality,
    normalize_codec,
)
from app.services.catalogo import album_in_catalog, artist_in_catalog
from app.services.duplicados import reported_groups
from app.services.frescura import task_freshness
from app.services.mundos import World, world_of
from app.services.mundos import in_lookup_scope as mundos_in_lookup_scope
from app.services.normalizacion import normalize_text
from app.services.problemas import (
    foreign_txt_condition,
    invalid_lrc_condition,
    length_unreadable_condition,
)

router = APIRouter(tags=["coverage"])


class _Letras:
    def __init__(self) -> None:
        self.files_total = 0
        self.buckets = {"synced": 0, "plain": 0, "instrumental": 0, "none": 0}
        self.expected = 0
        self.written = 0
        self.invalid = 0
        self.ocupado_por_ajeno = 0
        self.no_file = 0
        self.searched = 0
        self.manual = 0
        self.never_searched = 0
        self.possible_instrumental = 0
        self.review = 0
        self.casos_review: set[int] = set()
        self.casos_instrumental: set[int] = set()
        self.out_of_scope = 0
        self.pipeline = {
            "sound": 0,
            "invalid": 0,
            "found_not_written": 0,
            "not_found": 0,
            "possible_instrumental": 0,
            "never_searched": 0,
            "other": 0,
        }
        self.origen = {"lrclib": 0, "imported": 0, "human": 0, "other": 0}
        self.busquedas = {
            "searched": 0,
            "synced": 0,
            "plain": 0,
            "instrumental": 0,
            "not_found": 0,
            "possible_instrumental": 0,
            "other": 0,
        }

    def agregar(
        self,
        status: LyricsStatus | None,
        on_disk: bool,
        no_valida: bool,
        fuente: LyricsSource | None,
        buscada: bool,
        en_alcance: bool,
        letra: int | None = None,
        duda: VersionDoubt | None = None,
        oferta: bool = False,
        procedencia: bool = False,
    ) -> None:
        self.files_total += 1
        bucket = coverage_bucket(status)
        self.buckets[bucket] += 1
        if buscada:
            self.searched += 1
            if fuente in HUMAN_SOURCES:
                self.manual += 1
            elif fuente is not LyricsSource.IMPORT:
                self._busqueda(status, bucket)
        else:
            self.never_searched += 1
        if status is LyricsStatus.POSSIBLE_INSTRUMENTAL:
            self.possible_instrumental += 1
            if letra is not None:
                self.casos_instrumental.add(letra)
        elif needs_decision(status, duda, oferta, procedencia):
            self.review += 1
            if letra is not None:
                self.casos_review.add(letra)
        if expects_lrc_file(status):
            self.expected += 1
            if on_disk:
                self.written += 1
                if no_valida:
                    self.invalid += 1
                    self.pipeline["invalid"] += 1
                else:
                    self.pipeline["sound"] += 1
                    if fuente in HUMAN_SOURCES:
                        self.origen["human"] += 1
                    elif fuente is LyricsSource.IMPORT:
                        self.origen["imported"] += 1
                    elif fuente is LyricsSource.LRCLIB:
                        self.origen["lrclib"] += 1
                    else:
                        self.origen["other"] += 1
            else:
                self.pipeline["found_not_written"] += 1
                if no_valida:
                    self.ocupado_por_ajeno += 1
        elif bucket != "none":
            self.no_file += 1
        elif status is None:
            if en_alcance:
                self.pipeline["never_searched"] += 1
            else:
                self.out_of_scope += 1
        elif status is LyricsStatus.NOT_FOUND:
            self.pipeline["not_found"] += 1
        elif status is LyricsStatus.POSSIBLE_INSTRUMENTAL:
            self.pipeline["possible_instrumental"] += 1
        else:
            self.pipeline["other"] += 1

    def _busqueda(self, status: LyricsStatus | None, bucket: str) -> None:
        self.busquedas["searched"] += 1
        if bucket in ("synced", "plain", "instrumental"):
            self.busquedas[bucket] += 1
        elif status is LyricsStatus.NOT_FOUND:
            self.busquedas["not_found"] += 1
        elif status is LyricsStatus.POSSIBLE_INSTRUMENTAL:
            self.busquedas["possible_instrumental"] += 1
        else:
            self.busquedas["other"] += 1

    def publicar(self) -> dict[str, Any]:
        with_lyrics = _covered(
            self.buckets["synced"], self.buckets["plain"], self.buckets["instrumental"]
        )
        return {
            "files_total": self.files_total,
            "with_lyrics": with_lyrics,
            "pct": pct(with_lyrics, self.files_total),
            "breakdown": dict(self.buckets),
            "expected_on_disk": self.expected,
            "written": self.written,
            "written_pct": pct(self.written, self.expected),
            "searched": self.searched,
            "invalid": self.invalid,
            "manual": self.manual,
            "possible_instrumental": self.possible_instrumental,
            "review": self.review,
            "never_searched": self.never_searched,
            "addressable": self.files_total - self.no_file - self.out_of_scope,
            "out_of_scope": self.out_of_scope,
            "pipeline": dict(self.pipeline),
            "sound_origin": dict(self.origen),
            "search_results": dict(self.busquedas),
            "covered_without_file": self.no_file,
        }


@router.get("/coverage", summary="Current coverage")
async def coverage(session: Session) -> dict[str, Any]:
    invalido = and_(File.has_lrc.is_(True), File.lrc_valid.is_(False))
    total = _Letras()
    por_mundo = {mundo: _Letras() for mundo in World}
    filas = await session.execute(
        select(
            File.path,
            File.catalog_status,
            Lyrics.status,
            FileLyrics.lrc_path.is_not(None),
            invalido,
            Lyrics.source,
            FileLyrics.id.is_not(None),
            Lyrics.id,
            Lyrics.version_doubt,
            Lyrics.synced_offer.is_not(None),
            Lyrics.provenance_doubt.is_not(None),
        )
        .select_from(File)
        .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
        .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
        .where(File.status == FileStatus.PRESENT)
    )
    for (
        ruta,
        catalogo,
        status,
        on_disk,
        no_valida,
        fuente,
        buscada,
        letra,
        duda,
        oferta,
        procedencia,
    ) in filas:
        mundo = world_of(ruta, catalogo)
        alcance = mundos_in_lookup_scope(ruta, catalogo)
        for acumulador in (total, por_mundo[mundo]):
            acumulador.agregar(
                status,
                bool(on_disk),
                bool(no_valida),
                fuente,
                bool(buscada),
                alcance,
                letra,
                duda,
                bool(oferta),
                bool(procedencia),
            )
    ilegibles = await _ilegibles_por_mundo(session)
    return {
        "lyrics_coverage": total.publicar(),
        "lyrics_by_world": {
            mundo.value: acumulador.publicar()
            for mundo, acumulador in por_mundo.items()
        },
        "own_collection_search": get_app_settings().search_own_collection,
        "library": {
            **await _library_totals(session),
            "files_by_world": {
                mundo.value: acumulador.files_total + ilegibles[mundo]
                for mundo, acumulador in por_mundo.items()
            },
        },
        "needs_you": await _needs_you(session, por_mundo, ilegibles),
        "freshness": await task_freshness(session),
        "audio_quality": await _quality_today(session),
    }


@router.get("/coverage/by-release-type", summary="Coverage by release type")
async def coverage_by_release_type(session: Session) -> dict[str, Any]:
    esperan_archivo = [estado for estado in LyricsStatus if expects_lrc_file(estado)]
    escrita = FileLyrics.lrc_path.is_not(None) & Lyrics.status.in_(esperan_archivo)
    no_valida = escrita & File.has_lrc.is_(True) & File.lrc_valid.is_(False)
    filas = await session.execute(
        select(
            Album.album_type,
            func.count(func.distinct(Album.id)),
            func.count(File.id),
            func.sum(cast(escrita, Integer)),
            func.sum(cast(no_valida, Integer)),
        )
        .select_from(Album)
        .join(Track, Track.album_id == Album.id)
        .join(
            File,
            (File.track_id == Track.id)
            & (File.status == FileStatus.PRESENT)
            & (File.catalog_status == CatalogStatus.CATALOGED),
        )
        .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
        .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
        .group_by(Album.album_type)
        .order_by(func.count(File.id).desc())
    )
    fuera = {World.OWN.value: 0, World.LOOSE.value: 0}
    for ruta, catalogo in await session.execute(
        select(File.path, File.catalog_status).where(
            File.status == FileStatus.PRESENT,
            File.catalog_status == CatalogStatus.UNCATALOGED,
        )
    ):
        mundo = world_of(ruta, catalogo)
        if mundo.value in fuera:
            fuera[mundo.value] += 1
    return {
        "uncataloged": sum(fuera.values()),
        "uncataloged_by_world": fuera,
        "items": [
            {
                "release_type": tipo or "unknown",
                "releases": releases,
                "files": archivos,
                "written": int(escritas or 0),
                "invalid": int(invalidas or 0),
                "sound": int(escritas or 0) - int(invalidas or 0),
            }
            for tipo, releases, archivos, escritas, invalidas in filas
        ],
    }


async def _library_totals(session: Session) -> dict[str, int]:
    catalogados = (
        await session.scalar(
            select(func.count()).select_from(Track).where(Track.in_catalog.is_(True))
        )
        or 0
    )
    en_disco = (
        await session.scalar(
            select(func.count())
            .select_from(Track)
            .where(Track.in_catalog.is_(True), Track.has_file.is_(True))
        )
        or 0
    )
    sin_catalogar = (
        await session.scalar(
            select(func.count())
            .select_from(File)
            .where(
                File.status == FileStatus.PRESENT,
                File.catalog_status == CatalogStatus.UNCATALOGED,
            )
        )
        or 0
    )
    artistas = (
        await session.scalar(
            select(func.count()).select_from(Artist).where(artist_in_catalog())
        )
        or 0
    )
    albumes = (
        await session.scalar(
            select(func.count()).select_from(Album).where(album_in_catalog())
        )
        or 0
    )
    return {
        "artists": artistas,
        "albums": albumes,
        "catalogued": catalogados,
        "on_disk": en_disco,
        "uncataloged": sin_catalogar,
        "missing": catalogados - en_disco,
        "expected": catalogados + sin_catalogar,
    }


async def _ilegibles_por_mundo(session: Session) -> dict[World, int]:
    cuenta = dict.fromkeys(World, 0)
    for ruta, catalogo in await session.execute(
        select(File.path, File.catalog_status).where(
            File.status == FileStatus.READ_ERROR
        )
    ):
        cuenta[world_of(ruta, catalogo)] += 1
    return cuenta


async def _needs_you(
    session: Session, letras: dict[World, _Letras], ilegibles: dict[World, int]
) -> dict[str, dict[str, int]]:
    filas: dict[str, dict[str, int]] = {}
    for mundo in (World.LIDARR, World.OWN):
        acumulador = letras[mundo]
        filas[mundo.value] = {
            "review": len(acumulador.casos_review),
            "possible_instrumental": len(acumulador.casos_instrumental),
            "lrc_invalid": 0,
            "lyric_unused": 0,
            "found_not_written": acumulador.pipeline["found_not_written"]
            - acumulador.ocupado_por_ajeno,
            "vanished": 0,
            "read_errors": 0,
            "length_unreadable": 0,
            "empty_folders": 0,
            "duplicate_files": 0,
        }
    filas[World.LIDARR.value]["loose"] = (
        letras[World.LOOSE].files_total + ilegibles[World.LOOSE]
    )

    def fila_de(ruta: str, catalogo: CatalogStatus) -> dict[str, int]:
        mundo = world_of(ruta, catalogo)
        return filas[World.OWN.value if mundo is World.OWN else World.LIDARR.value]

    for ruta, catalogo, estado in await session.execute(
        select(File.path, File.catalog_status, File.status).where(
            File.status.in_((FileStatus.MISSING, FileStatus.READ_ERROR))
        )
    ):
        clave = "vanished" if estado is FileStatus.MISSING else "read_errors"
        fila_de(ruta, catalogo)[clave] += 1
    for (ruta,) in await session.execute(
        select(File.path).where(invalid_lrc_condition())
    ):
        fila_de(ruta, CatalogStatus.CATALOGED)["lrc_invalid"] += 1
    presente = File.status == FileStatus.PRESENT
    for condicion, clave in (
        (presente & foreign_txt_condition(), "lyric_unused"),
        (presente & File.capture_rejected.is_not(None), "lyric_unused"),
        (length_unreadable_condition(), "length_unreadable"),
    ):
        for ruta, catalogo in await session.execute(
            select(File.path, File.catalog_status).where(condicion)
        ):
            fila_de(ruta, catalogo)[clave] += 1
    for carpeta in await carpetas_vacias.pending(session):
        fila_de(carpeta.path, CatalogStatus.UNCATALOGED)["empty_folders"] += 1
    for _hash, copias, _veredicto in await reported_groups(session):
        for copia in copias:
            fila_de(copia.path, copia.catalog_status)["duplicate_files"] += 1
    return filas


def map_row_key(
    grupo: Quality, bit_depth: int | None, bitrate: int | None
) -> str | None:
    if grupo is Quality.LOSSLESS:
        return None if bit_depth is None else f"depth-{bit_depth}"
    if grupo is Quality.LOSSY:
        suelo = classify_bitrate(bitrate)
        return None if suelo is None else f"bitrate-{suelo}"
    return None


_COLUMNAS_DE_MAS = 6


class _MapaDeCalidad:
    def __init__(self) -> None:
        self._celdas: dict[tuple[str, int | None], int] = {}
        self._codecs: dict[str, dict[str, int]] = {}
        self._filas: dict[str, dict[str, Any]] = {}
        self._rates: set[int] = set()
        self._sin_sitio = {"depth_unknown": 0, "bitrate_unknown": 0}

    def agregar(
        self,
        grupo: Quality,
        codec: str | None,
        bit_depth: int | None,
        bitrate: int | None,
        sample_rate: int | None,
        count: int,
    ) -> None:
        fila = self._clave(grupo, bit_depth, bitrate, count)
        if fila is None:
            return
        if sample_rate is not None:
            self._rates.add(sample_rate)
        self._celdas[fila, sample_rate] = (
            self._celdas.get((fila, sample_rate), 0) + count
        )
        self._filas[fila]["files"] += count
        nombre = normalize_codec(codec) or "unknown"
        suyos = self._codecs.setdefault(fila, {})
        suyos[nombre] = suyos.get(nombre, 0) + count

    def _clave(
        self, grupo: Quality, bit_depth: int | None, bitrate: int | None, count: int
    ) -> str | None:
        clave = map_row_key(grupo, bit_depth, bitrate)
        if grupo is Quality.LOSSLESS:
            if clave is None:
                self._sin_sitio["depth_unknown"] += count
                return None
            self._filas.setdefault(
                clave,
                {
                    "key": clave,
                    "kind": "depth",
                    "label": f"{bit_depth} bit",
                    "depth": bit_depth,
                    "sort": bit_depth,
                    "files": 0,
                },
            )
            return clave
        if grupo is Quality.LOSSY:
            if clave is None:
                self._sin_sitio["bitrate_unknown"] += count
                return None
            for otro in servicio_audio.BITRATE_TIERS:
                self._filas.setdefault(
                    f"bitrate-{otro}",
                    {
                        "key": f"bitrate-{otro}",
                        "kind": "bitrate",
                        "label": None,
                        "floor_kbps": otro,
                        "sort": otro,
                        "files": 0,
                    },
                )
            return clave
        return None

    def publicar(self) -> dict[str, Any]:
        estandar = set(servicio_audio.STANDARD_SAMPLE_RATES)
        por_frecuencia: dict[int, int] = {}
        for (_fila, rate), n in self._celdas.items():
            if rate is not None and rate not in estandar:
                por_frecuencia[rate] = por_frecuencia.get(rate, 0) + n
        extras = sorted(por_frecuencia, key=lambda rate: (-por_frecuencia[rate], rate))
        plegadas = set(extras[_COLUMNAS_DE_MAS:])
        rates = sorted(self._rates - plegadas | estandar)

        def orden(fila: dict[str, Any]) -> tuple[int, int]:
            return (0 if fila["kind"] == "depth" else 1, -fila["sort"])

        filas = sorted(self._filas.values(), key=orden)
        return {
            "rates": rates,
            "rows": [
                {
                    **fila,
                    "cells": [
                        self._celdas.get((fila["key"], rate), 0) for rate in rates
                    ],
                    "rate_unknown": self._celdas.get((fila["key"], None), 0),
                    "rate_other": sum(
                        (self._celdas.get((fila["key"], rate), 0) for rate in plegadas)
                    ),
                    "codecs": [
                        {"codec": nombre, "files": n}
                        for nombre, n in sorted(
                            self._codecs.get(fila["key"], {}).items(),
                            key=lambda par: -par[1],
                        )
                    ],
                }
                for fila in filas
            ],
            "profiles": self._perfiles(filas, rates),
            "unplaced": dict(self._sin_sitio),
        }

    def _perfiles(
        self, filas: list[dict[str, Any]], rates: list[int]
    ) -> list[dict[str, Any]]:
        publicados = []
        for perfil in servicio_audio.QUALITY_PROFILES:
            claves = [
                fila["key"]
                for fila in filas
                if fila["kind"] == "depth"
                and fila["depth"] >= perfil.min_depth
                and (perfil.max_depth is None or fila["depth"] <= perfil.max_depth)
            ]
            suyas = [
                rate
                for rate in rates
                if rate >= perfil.min_rate
                and (perfil.max_rate is None or rate <= perfil.max_rate)
            ]
            archivos = sum(
                (
                    self._celdas.get((clave, rate), 0)
                    for clave in claves
                    for rate in suyas
                )
            )
            if not archivos:
                continue
            publicados.append(
                {
                    "key": perfil.key,
                    "label": perfil.label,
                    "files": archivos,
                    "rows": claves,
                    "rates": suyas,
                }
            )
        publicados.extend(self._sub_cd(filas, rates))
        peor = f"bitrate-{servicio_audio.BITRATE_TIERS[-1]}"
        suyas = [rate for rate in rates if self._celdas.get((peor, rate), 0)]
        suyos = sum((self._celdas.get((peor, rate), 0) for rate in suyas))
        if any((f["key"] == peor for f in filas)) and suyos:
            publicados.append(
                {
                    "key": "worth_replacing",
                    "label": "Worth replacing",
                    "files": suyos,
                    "rows": [peor],
                    "rates": suyas,
                }
            )
        return publicados

    def _sub_cd(
        self, filas: list[dict[str, Any]], rates: list[int]
    ) -> list[dict[str, Any]]:
        profundidades = [fila for fila in filas if fila["kind"] == "depth"]
        todas = [fila["key"] for fila in profundidades]
        bajas = [fila["key"] for fila in profundidades if fila["depth"] < 16]
        lentas = [rate for rate in rates if rate < servicio_audio.CD_RATE_HZ]
        celdas = {(clave, rate) for clave in todas for rate in lentas} | {
            (clave, rate) for clave in bajas for rate in rates
        }
        archivos = sum((self._celdas.get(celda, 0) for celda in celdas))
        zonas = []
        if any(
            (self._celdas.get((clave, rate), 0) for clave in todas for rate in lentas)
        ):
            zonas.append(("sub_cd", todas, lentas))
        if bajas:
            zonas.append(("sub_cd_rows", bajas, rates))
        return [
            {
                "key": clave,
                "label": "Sub-CD",
                "files": archivos,
                "rows": claves,
                "rates": frecuencias,
                "labelled": n == 0,
            }
            for n, (clave, claves, frecuencias) in enumerate(zonas)
        ]


class _Calidad:
    def __init__(self) -> None:
        self.reparto = {
            "lossless": 0,
            "lossy": 0,
            "unknown": 0,
            "hi_res": 0,
            "depth_unknown": 0,
            "files_total": 0,
        }
        self.por_codec: dict[str | None, dict[str, Any]] = {}
        self.mapa = _MapaDeCalidad()

    def agregar(
        self,
        codec: str | None,
        bit_depth: int | None,
        bitrate: int | None,
        sample_rate: int | None,
        count: int = 1,
    ) -> None:
        grupo, alta = classify_quality(codec, bit_depth)
        self.reparto[grupo.value] += count
        self.reparto["files_total"] += count
        nombre = normalize_codec(codec)
        entrada = self.por_codec.setdefault(
            nombre,
            {
                "codec": nombre,
                "quality": grupo.value,
                "files": 0,
                "depth": None,
                "bitrate_tiers": None,
                "bitrate_unknown": None,
            },
        )
        entrada["files"] += count
        self.mapa.agregar(grupo, codec, bit_depth, bitrate, sample_rate, count)
        if grupo is Quality.LOSSLESS:
            if entrada["depth"] is None:
                entrada["depth"] = {"hi_res": 0, "standard": 0, "unknown": 0}
            if alta is None:
                entrada["depth"]["unknown"] += count
                self.reparto["depth_unknown"] += count
            elif alta:
                entrada["depth"]["hi_res"] += count
                self.reparto["hi_res"] += count
            else:
                entrada["depth"]["standard"] += count
        elif grupo is Quality.LOSSY:
            if entrada["bitrate_tiers"] is None:
                entrada["bitrate_tiers"] = {
                    suelo: 0 for suelo in servicio_audio.BITRATE_TIERS
                }
                entrada["bitrate_unknown"] = 0
            suelo = classify_bitrate(bitrate)
            if suelo is None:
                entrada["bitrate_unknown"] += count
            else:
                entrada["bitrate_tiers"][suelo] += count

    def publicar(self) -> dict[str, Any]:
        codecs = []
        for entrada in sorted(self.por_codec.values(), key=lambda e: -e["files"]):
            tramos = entrada["bitrate_tiers"]
            codecs.append(
                {
                    **entrada,
                    "bitrate_tiers": None
                    if tramos is None
                    else [
                        {"floor_kbps": suelo, "files": tramos[suelo]}
                        for suelo in servicio_audio.BITRATE_TIERS
                    ],
                }
            )
        return {**self.reparto, "codecs": codecs, "map": self.mapa.publicar()}


async def _quality_today(session: Session) -> dict[str, Any]:
    total = _Calidad()
    por_mundo = {mundo: _Calidad() for mundo in World}
    dos_mundos = _Calidad()
    filas = await session.execute(
        select(
            File.path,
            File.catalog_status,
            File.codec,
            File.bit_depth,
            File.bitrate,
            File.sample_rate,
        ).where(File.status == FileStatus.PRESENT)
    )
    for ruta, catalogo, codec, bit_depth, bitrate, sample_rate in filas:
        mundo = world_of(ruta, catalogo)
        acumuladores = [total, por_mundo[mundo]]
        if mundo is not World.LOOSE:
            acumuladores.append(dos_mundos)
        for acumulador in acumuladores:
            acumulador.agregar(codec, bit_depth, bitrate, sample_rate)
    formatos_por_mundo = await formatos.breakdown_by_world(session)
    return {
        **total.publicar(),
        "formats": formatos_por_mundo["total"],
        "formats_read_errors": formatos_por_mundo["read_errors"],
        "not_catalogued": await formatos.unwatched_formats(
            session, get_app_settings().audio_extensions
        ),
        "both_worlds": dos_mundos.publicar(),
        "by_world": {
            mundo.value: {
                **acumulador.publicar(),
                "formats": formatos_por_mundo[mundo.value],
            }
            for mundo, acumulador in por_mundo.items()
        },
    }


@router.get("/coverage/history", summary="Coverage over time")
async def coverage_history(
    session: Session,
    days: int = Query(365, ge=1, le=3650),
    artist_id: int | None = Query(None, ge=1, le=SQLITE_MAX_INT),
) -> dict[str, Any]:
    since = (local_now() - timedelta(days=days)).date()
    rows = list(
        await session.scalars(
            select(CoverageSnapshot)
            .where(
                CoverageSnapshot.captured_on >= since,
                CoverageSnapshot.artist_id.is_(artist_id)
                if artist_id is None
                else CoverageSnapshot.artist_id == artist_id,
            )
            .order_by(CoverageSnapshot.captured_on)
        )
    )
    mejoras = await _upgrades_by_day(session, since=since, artist_id=artist_id)
    return {
        "points": [
            {
                "date": row.captured_on.isoformat(),
                "replacements": mejoras.get(row.captured_on.isoformat(), (0, 0))[0],
                "upgrades": mejoras.get(row.captured_on.isoformat(), (0, 0))[1],
                "files_total": row.files_total,
                "synced": row.lyrics_synced,
                "plain": row.lyrics_plain,
                "instrumental": row.lyrics_instrumental,
                "none": row.lyrics_missing,
                "coverage_pct": pct(
                    _covered(
                        row.lyrics_synced, row.lyrics_plain, row.lyrics_instrumental
                    ),
                    row.files_total,
                ),
                "expected_on_disk": row.lyrics_expected_on_disk,
                "written": row.lyrics_written,
                "written_pct": pct(row.lyrics_written, row.lyrics_expected_on_disk),
                "completeness_pct": pct(
                    row.catalog_tracks_with_file, row.catalog_tracks_total
                ),
                "artists": row.artists_total,
                "albums": row.albums_total,
                "uncataloged": row.files_uncataloged,
                "invalid": row.lyrics_invalid,
                "sound": row.lyrics_written - row.lyrics_invalid
                if row.lyrics_invalid is not None
                else None,
                "lossless": row.files_lossless,
                "lossy": row.files_lossy,
                "unknown": row.files_unknown,
                "hi_res": row.files_hi_res,
                "depth_unknown": row.files_depth_unknown,
                "lossless_pct": pct(row.files_lossless, row.files_total)
                if row.files_lossless is not None
                else None,
            }
            for row in rows
        ]
    }


async def _upgrades_by_day(
    session: Session, *, since: date, artist_id: int | None
) -> dict[str, tuple[int, int]]:
    antes_de = ActionLog.detail["old_codec"].as_string()
    despues_de = ActionLog.detail["new_codec"].as_string()
    dia_de = func.strftime("%Y-%m-%d %H:%M", ActionLog.occurred_at)
    consulta = select(dia_de, antes_de, despues_de, func.count()).where(
        ActionLog.action == ActionType.FILE_REPLACED,
        ActionLog.occurred_at >= local_midnight_utc(since),
    )
    if artist_id is not None:
        consulta = (
            consulta.join(File, File.id == ActionLog.entity_id)
            .join(Track, Track.id == File.track_id)
            .join(Album, Album.id == Track.album_id)
            .where(Album.artist_id == artist_id)
        )
    filas = await session.execute(consulta.group_by(dia_de, antes_de, despues_de))
    por_dia: dict[str, tuple[int, int]] = {}
    for minuto, codec_antes, codec_despues, cuantos in filas:
        dia = local_day(datetime.strptime(minuto, "%Y-%m-%d %H:%M")).isoformat()
        total, mejoras = por_dia.get(dia, (0, 0))
        antes = classify_quality(
            codec_antes if isinstance(codec_antes, str) else None, None
        )[0]
        despues = classify_quality(
            codec_despues if isinstance(codec_despues, str) else None, None
        )[0]
        subio = antes is Quality.LOSSY and despues is Quality.LOSSLESS
        por_dia[dia] = (total + cuantos, mejoras + (cuantos if subio else 0))
    return por_dia


@router.get("/coverage/by-artist", summary="Coverage by artist")
async def coverage_by_artist(session: Session) -> dict[str, Any]:
    invalido = and_(File.has_lrc.is_(True), File.lrc_valid.is_(False))
    filas = await session.execute(
        select(
            File.path,
            File.catalog_status,
            File.tag_artist,
            Artist.id,
            Artist.name,
            Lyrics.status,
            FileLyrics.lrc_path.is_not(None),
            invalido,
            Lyrics.source,
            FileLyrics.id.is_not(None),
        )
        .select_from(File)
        .outerjoin(Track, File.track_id == Track.id)
        .outerjoin(Album, Track.album_id == Album.id)
        .outerjoin(Artist, Album.artist_id == Artist.id)
        .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
        .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
        .where(File.status == FileStatus.PRESENT)
    )
    por_artista: dict[tuple[str, int | None, str], _Letras] = {}
    formas: dict[tuple[str, int | None, str], Counter[str]] = {}
    sin_artista = {World.LIDARR.value: 0, World.OWN.value: 0, World.LOOSE.value: 0}
    for (
        ruta,
        catalogo,
        etiqueta,
        artista_id,
        nombre,
        status,
        on_disk,
        no_valida,
        fuente,
        buscada,
    ) in filas:
        mundo = world_of(ruta, catalogo)
        if mundo is World.LIDARR and nombre:
            clave = (mundo.value, artista_id, nombre)
        elif mundo is World.OWN and etiqueta and normalize_text(etiqueta):
            clave = (mundo.value, None, normalize_text(etiqueta))
            formas.setdefault(clave, Counter())[etiqueta.strip()] += 1
        else:
            sin_artista[mundo.value] += 1
            continue
        acumulador = por_artista.setdefault(clave, _Letras())
        acumulador.agregar(
            status,
            bool(on_disk),
            bool(no_valida),
            fuente,
            bool(buscada),
            mundos_in_lookup_scope(ruta, catalogo),
        )
    items = []
    for clave, acumulador in por_artista.items():
        mundo, artista_id, nombre = clave
        if clave in formas:
            nombre = formas[clave].most_common(1)[0][0]
        cifras = acumulador.publicar()
        items.append(
            {
                "world": mundo,
                "artist_id": artista_id,
                "name": nombre,
                "files_total": cifras["files_total"],
                "synced": cifras["breakdown"]["synced"],
                "plain": cifras["breakdown"]["plain"],
                "instrumental": cifras["breakdown"]["instrumental"],
                "none": cifras["breakdown"]["none"],
                "coverage_pct": cifras["pct"],
                "expected_on_disk": cifras["expected_on_disk"],
                "written": cifras["written"],
                "written_pct": cifras["written_pct"],
                "never_searched": cifras["pipeline"]["never_searched"],
                "not_found": cifras["pipeline"]["not_found"]
                + cifras["pipeline"]["possible_instrumental"],
            }
        )
    items.sort(key=lambda i: (i["name"].casefold(), i["world"]))
    return {"items": items, "without_artist": sin_artista}


def _covered(synced: int, plain: int, instrumental: int) -> int:
    return synced + plain + instrumental
