from __future__ import annotations
import asyncio
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from sqlalchemy import or_, select
from app.clients.lidarr import CIRCUIT_NAME as LIDARR_CIRCUIT
from app.clients.lidarr import LidarrBusy, LidarrError, LidarrNotFound
from app.core.circuito import get_circuit
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings, is_configured
from app.db.base import utcnow
from app.db.enums import RunStatus, WebhookMode, WebhookOutcome
from app.db.models import Artist, LidarrRootFolder, Task
from app.db.session import session_scope
from app.processes import (
    p1_sincronizacion,
    p2_escaneo,
    p3_reconciliacion,
    p7_mantenimiento,
)
from app.services.pasadas import (
    ArtistGone,
    NoFolderToScan,
    artist_file_ids,
    artist_folders,
    refresh_pass,
    search_files,
)
from app.services.tareas import ExpectedStop, TaskBusy, runs_on_its_own
from app.services.webhook_cola import Pending, WebhookQueue, get_queue
from app.services.webhook_corridas import record_run

log = get_logger("WebhookProcessor")
TICK_S = 5.0


class _RootNotResolved(ExpectedStop):
    def __init__(self) -> None:
        super().__init__(
            "The artist's root folder is not resolved, so its files were not scanned."
        )


@dataclass
class _Avalanche:
    received_at: datetime
    last_received_at: datetime
    events: Counter[str] = field(default_factory=Counter)
    artists: set[str] = field(default_factory=set)

    def absorb(self, grupo: Pending) -> None:
        self.events.update(grupo.events)
        self.artists.add(grupo.artist.key)
        if grupo.received_at is not None and grupo.received_at < self.received_at:
            self.received_at = grupo.received_at
        if grupo.last_received_at is not None:
            self.last_received_at = max(self.last_received_at, grupo.last_received_at)


class WebhookProcessor:
    def __init__(self, queue: WebhookQueue | None = None) -> None:
        self._queue = queue or get_queue()
        self._avalanche: _Avalanche | None = None
        self._last_full_at: float | None = None

    @property
    def mode(self) -> str:
        if self._avalanche is not None:
            return "waiting_for_calm"
        return "idle" if self._queue.pending_artists == 0 else "processing"

    async def tick(self, now: float | None = None) -> None:
        ahora = time.monotonic() if now is None else now
        settings = get_app_settings()
        cola = self._queue
        if not await _ready():
            if cola.pending_artists:
                await cola.take_all()
            self._avalanche = None
            return
        if self._avalanche is None and (
            cola.overflowed or cola.pending_artists > settings.webhook_avalanche_artists
        ):
            ahora_utc = utcnow()
            self._avalanche = _Avalanche(
                received_at=ahora_utc, last_received_at=ahora_utc
            )
            log.info(
                "Many artists changed in Lidarr at once (%d waiting): Lydarr waits for it to calm down and then runs one full sync",
                cola.pending_artists,
            )
        if self._avalanche is not None:
            for grupo in await cola.take_all():
                self._avalanche.absorb(grupo)
            calma = (
                cola.last_event_at is None
                or ahora - cola.last_event_at >= settings.webhook_calm_s
            )
            tope = (
                self._last_full_at is not None
                and ahora - self._last_full_at
                < settings.webhook_full_sync_min_interval_s
            )
            if calma and (not tope):
                await self._run_full(ahora)
            return
        for grupo in await cola.take_ripe(settings.webhook_window_s, now=ahora):
            await self._process(grupo, ahora)

    async def _run_full(self, ahora: float) -> None:
        avalancha = self._avalanche
        assert avalancha is not None
        comun: dict[str, Any] = {
            "received_at": avalancha.received_at,
            "mode": WebhookMode.AVALANCHE,
            "events": avalancha.events,
            "artists": len(avalancha.artists),
        }
        if await _covered_since(avalancha.last_received_at):
            self._avalanche = None
            await record_run(outcome=WebhookOutcome.COVERED, **comun)
            return
        try:
            resultado = await refresh_pass(
                p1_sincronizacion.sync_catalog,
                folder=None,
                what="the whole library, after many changes in Lidarr",
            )
        except TaskBusy:
            return
        except LidarrError as error:
            self._avalanche = None
            self._last_full_at = ahora
            await record_run(
                outcome=WebhookOutcome.LIDARR_DOWN, detail=str(error), **comun
            )
            return
        except Exception as error:
            self._avalanche = None
            self._last_full_at = ahora
            log.exception("The full sync after Lidarr events failed")
            await record_run(
                outcome=WebhookOutcome.FAILED, detail=type(error).__name__, **comun
            )
            return
        self._avalanche = None
        self._last_full_at = ahora
        await record_run(
            outcome=WebhookOutcome.SYNCED,
            detail=_detalle(resultado) or "Lyrics are left to Find lyrics.",
            **comun,
        )

    async def _process(self, grupo: Pending, ahora: float) -> None:
        artista = grupo.artist
        comun: dict[str, Any] = {
            "received_at": grupo.received_at,
            "mode": WebhookMode.NORMAL,
            "events": grupo.events,
            "artist_name": artista.name,
            "lidarr_id": artista.lidarr_id,
            "mbid": artista.mbid,
        }
        if await _covered_since(grupo.last_received_at):
            await record_run(outcome=WebhookOutcome.COVERED, **comun)
            return
        if _artist_deleted(grupo):
            await record_run(
                outcome=WebhookOutcome.DEFERRED,
                detail="Lidarr no longer has this artist; the scheduled sync updates it.",
                **comun,
            )
            return
        if get_circuit(LIDARR_CIRCUIT).known_down:
            await record_run(outcome=WebhookOutcome.LIDARR_DOWN, **comun)
            return
        conocido = await _known_artist(artista.mbid, artista.lidarr_id)
        if conocido is not None and await _root_unresolved(conocido.root_folder_id):
            await record_run(outcome=WebhookOutcome.ROOT_NOT_RESOLVED, **comun)
            return
        lidarr_id = artista.lidarr_id
        if lidarr_id is None and conocido is not None:
            lidarr_id = conocido.lidarr_id
        if lidarr_id is None:
            await record_run(
                outcome=WebhookOutcome.FAILED,
                detail="The event carried no Lidarr id.",
                **comun,
            )
            return
        try:
            resultado = await refresh_pass(
                lambda: p1_sincronizacion.sync_artist(lidarr_id, mbid=artista.mbid),
                folder=lambda session: _folders_after_sync(
                    session, artista.mbid, lidarr_id
                ),
                what=f"artist {(artista.name or str(lidarr_id))[:120]}, after a change in Lidarr",
            )
        except TaskBusy:
            await self._queue.give_back(grupo, now=ahora)
            return
        except _RootNotResolved:
            await record_run(outcome=WebhookOutcome.ROOT_NOT_RESOLVED, **comun)
            return
        except NoFolderToScan as error:
            await record_run(
                outcome=WebhookOutcome.DEFERRED, detail=str(error), **comun
            )
            return
        except ArtistGone:
            await record_run(
                outcome=WebhookOutcome.DEFERRED,
                detail="Lidarr no longer has this artist; the scheduled sync updates it.",
                **comun,
            )
            return
        except LidarrBusy as error:
            await record_run(
                outcome=WebhookOutcome.DEFERRED, detail=str(error), **comun
            )
            return
        except LidarrNotFound as error:
            await record_run(outcome=WebhookOutcome.FAILED, detail=str(error), **comun)
            return
        except LidarrError as error:
            await record_run(
                outcome=WebhookOutcome.LIDARR_DOWN, detail=str(error), **comun
            )
            return
        except Exception as error:
            log.exception(
                "Processing a Lidarr event for %s failed", (artista.name or "")[:120]
            )
            await record_run(
                outcome=WebhookOutcome.FAILED, detail=type(error).__name__, **comun
            )
            return
        letras, detalle = (0, _detalle(resultado))
        if grupo.needs_lyrics and (not _busca_sola()):
            detalle = "Find lyrics is not on, so no lyrics were searched."
        elif grupo.needs_lyrics:
            letras, aviso = await _search_lyrics(artista.mbid, lidarr_id)
            detalle = aviso or detalle
        await record_run(
            outcome=WebhookOutcome.SYNCED, lyrics_found=letras, detail=detalle, **comun
        )


def _artist_deleted(grupo: Pending) -> bool:
    tipos = {tipo.strip().lower() for tipo in grupo.events}
    return "artistdelete" in tipos and "artistadd" not in tipos


def _busca_sola() -> bool:
    return get_app_settings().find_lyrics_decided and runs_on_its_own(
        p7_mantenimiento.TASK_RETRY_LYRICS
    )


async def _search_lyrics(mbid: str | None, lidarr_id: int) -> tuple[int, str | None]:
    conocido = await _known_artist(mbid, lidarr_id)
    if conocido is None:
        return (0, None)
    async with session_scope() as session:
        ids = await artist_file_ids(session, conocido.id)
    try:
        resultado = await search_files(ids)
    except TaskBusy:
        return (0, "Lyrics search was busy; Find lyrics picks them up.")
    return (int(resultado.get("synced", 0)) + int(resultado.get("plain", 0)), None)


async def _folders_after_sync(
    session: Any, mbid: str | None, lidarr_id: int
) -> list[str] | None:
    conocido = await _known_artist(mbid, lidarr_id, session=session)
    if conocido is None:
        return None
    if await _root_unresolved(conocido.root_folder_id, session=session):
        raise _RootNotResolved
    return await artist_folders(session, conocido.id)


async def _known_artist(
    mbid: str | None, lidarr_id: int | None, *, session: Any = None
) -> Artist | None:
    condiciones = []
    if mbid:
        condiciones.append(Artist.mbid == mbid)
    if lidarr_id is not None:
        condiciones.append(Artist.lidarr_id == lidarr_id)
    if not condiciones:
        return None

    async def _buscar(sesion: Any) -> Artist | None:
        filas = list(await sesion.scalars(select(Artist).where(or_(*condiciones))))
        return next((fila for fila in filas if mbid and fila.mbid == mbid), None) or (
            filas[0] if filas else None
        )

    if session is not None:
        return await _buscar(session)
    async with session_scope() as sesion:
        return await _buscar(sesion)


async def _root_unresolved(root_folder_id: int | None, *, session: Any = None) -> bool:
    if root_folder_id is None:
        return False

    async def _mirar(sesion: Any) -> bool:
        raiz = await sesion.get(LidarrRootFolder, root_folder_id)
        return raiz is not None and raiz.path is None

    if session is not None:
        return await _mirar(session)
    async with session_scope() as sesion:
        return await _mirar(sesion)


async def _ready() -> bool:
    if not is_configured():
        return False
    async with session_scope() as session:
        alguno = await session.scalar(
            select(Artist.id).where(Artist.lidarr_id.is_not(None)).limit(1)
        )
    return alguno is not None


async def _covered_since(desde: datetime | None) -> bool:
    if desde is None:
        return False
    nombres = (
        p1_sincronizacion.TASK_NAME,
        p2_escaneo.TASK_NAME,
        p3_reconciliacion.TASK_NAME,
    )
    async with session_scope() as session:
        filas = {
            fila.name: fila
            for fila in await session.scalars(
                select(Task).where(Task.name.in_(nombres))
            )
        }
    for nombre in nombres:
        fila = filas.get(nombre)
        if (
            fila is None
            or fila.last_status is not RunStatus.COMPLETE
            or fila.last_run_at is None
            or (fila.last_run_at < desde)
        ):
            return False
    escaneo = filas[p2_escaneo.TASK_NAME].last_detail or {}
    return bool(escaneo.get("full_scan"))


def _detalle(resultado: dict[str, Any]) -> str | None:
    escaneo = (resultado.get("scan") or {}).get("status")
    if escaneo and escaneo != RunStatus.COMPLETE.value:
        mensaje = (resultado.get("scan") or {}).get("message")
        return f"Scan {escaneo}: {mensaje}" if mensaje else f"Scan {escaneo}."
    return None


_processor: WebhookProcessor | None = None


def get_processor() -> WebhookProcessor:
    global _processor
    if _processor is None:
        _processor = WebhookProcessor()
    return _processor


async def run_forever() -> None:
    procesador = get_processor()
    while True:
        try:
            await procesador.tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("The Lidarr webhook processor failed; it keeps running")
        await asyncio.sleep(TICK_S)
