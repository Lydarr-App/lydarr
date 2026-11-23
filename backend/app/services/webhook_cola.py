from __future__ import annotations
import asyncio
import time
from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from app.db.base import utcnow

MAX_QUEUED = 500


class Action(StrEnum):
    IMPORT = "import"
    SYNC = "sync"
    TEST = "test"
    IGNORE = "ignore"


_ACTIONS = {
    "download": Action.IMPORT,
    "rename": Action.SYNC,
    "artistadd": Action.SYNC,
    "artistdelete": Action.SYNC,
    "albumdelete": Action.SYNC,
    "test": Action.TEST,
    "retag": Action.IGNORE,
}


def classify(payload: dict[str, Any]) -> Action:
    tipo = payload.get("eventType")
    if not isinstance(tipo, str):
        return Action.IGNORE
    return action_of_type(tipo)


def action_of_type(tipo: str) -> Action:
    return _ACTIONS.get(tipo.strip().lower(), Action.IGNORE)


_MAX_ID = 2**31 - 1
_MAX_MBID = 64
_MAX_NAME = 300
INVALID_BODY = "(invalid body)"
WRONG_TOKEN = "(wrong token)"
_MAX_TYPE = 40


def event_type_of(payload: dict[str, Any]) -> str:
    tipo = payload.get("eventType")
    if not isinstance(tipo, str) or not tipo.strip():
        return "(no type)"
    return tipo.strip()[:_MAX_TYPE]


@dataclass
class ArtistRef:
    lidarr_id: int | None
    mbid: str | None
    name: str | None

    @property
    def key(self) -> str:
        if self.mbid:
            return f"mbid:{self.mbid}"
        if self.lidarr_id is not None:
            return f"id:{self.lidarr_id}"
        return f"name:{self.name}" if self.name else "unknown"


def artist_of(payload: dict[str, Any]) -> ArtistRef | None:
    artist = payload.get("artist")
    if not isinstance(artist, dict):
        return None
    mbid = artist.get("mbId")
    name = artist.get("name")
    ref = ArtistRef(
        lidarr_id=_as_int(artist.get("id")),
        mbid=mbid.strip()[:_MAX_MBID] or None if isinstance(mbid, str) else None,
        name=name[:_MAX_NAME] if isinstance(name, str) else None,
    )
    return ref if ref.key != "unknown" else None


@dataclass
class Pending:
    artist: ArtistRef
    events: Counter[str] = field(default_factory=Counter)
    needs_lyrics: bool = False
    first_at: float = 0.0
    last_at: float = 0.0
    received_at: Any = None
    last_received_at: Any = None


class WebhookQueue:
    def __init__(self) -> None:
        self._pending: dict[str, Pending] = {}
        self._lock = asyncio.Lock()
        self.received = 0
        self.ignored = 0
        self.dropped_overflow = 0
        self.last_test_at: Any = None
        self.last_event_at: float | None = None
        self.overflowed = False

    async def add(self, payload: dict[str, Any], now: float | None = None) -> Action:
        ahora = time.monotonic() if now is None else now
        accion = classify(payload)
        async with self._lock:
            self.received += 1
            if accion is Action.TEST:
                self.last_test_at = utcnow()
                return accion
            artista = artist_of(payload)
            if accion is Action.IGNORE or artista is None:
                self.ignored += 1
                return Action.IGNORE
            grupo = self._pending.get(artista.key)
            if grupo is None:
                if len(self._pending) >= MAX_QUEUED:
                    self.dropped_overflow += 1
                    self.overflowed = True
                    self.last_event_at = ahora
                    return Action.IGNORE
                grupo = Pending(artist=artista, first_at=ahora, received_at=utcnow())
                self._pending[artista.key] = grupo
            grupo.events[event_type_of(payload)] += 1
            grupo.needs_lyrics = grupo.needs_lyrics or accion is Action.IMPORT
            grupo.last_at = ahora
            grupo.last_received_at = utcnow()
            self.last_event_at = ahora
            if artista.lidarr_id is not None:
                grupo.artist.lidarr_id = artista.lidarr_id
            return accion

    async def take_ripe(
        self, window_s: float, now: float | None = None
    ) -> list[Pending]:
        ahora = time.monotonic() if now is None else now
        async with self._lock:
            maduros = [
                clave
                for clave, grupo in self._pending.items()
                if ahora - grupo.last_at >= window_s
            ]
            return [self._pending.pop(clave) for clave in maduros]

    async def take_all(self) -> list[Pending]:
        async with self._lock:
            grupos = list(self._pending.values())
            self._pending.clear()
            self.overflowed = False
            return grupos

    async def give_back(self, grupo: Pending, now: float | None = None) -> None:
        ahora = time.monotonic() if now is None else now
        async with self._lock:
            actual = self._pending.get(grupo.artist.key)
            if actual is not None:
                actual.events.update(grupo.events)
                actual.needs_lyrics = actual.needs_lyrics or grupo.needs_lyrics
                actual.first_at = min(actual.first_at, grupo.first_at)
                actual.received_at = grupo.received_at
                return
            grupo.last_at = ahora
            self._pending[grupo.artist.key] = grupo

    @property
    def pending_artists(self) -> int:
        return len(self._pending)


_queue = WebhookQueue()


def get_queue() -> WebhookQueue:
    return _queue


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        numero = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return numero if 0 <= numero <= _MAX_ID else None
