from __future__ import annotations
import asyncio
import logging
import os
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Self
import httpx
from app.clients.salida import outbound_options
from app.core.circuito import get_circuit
from app.core.registro import get_logger, mask_secrets
from app.core.settings_store import get_app_settings
from app.core.tasa import backoff_delay
from app.db.base import SQLITE_MAX_INT
from app.services.audio import usable_duration
from app.services.rutas import translate_from_lidarr
from app.services.tareas import ExpectedStop

log = get_logger("LidarrClient")
API_PATH = "/api/v1"
CIRCUIT_NAME = "lidarr"
LONG_COMMANDS = frozenset(
    {
        "BulkMoveArtist",
        "BulkRefreshArtist",
        "DownloadedAlbumsScan",
        "ManualImport",
        "MoveArtist",
        "RefreshAlbum",
        "RefreshArtist",
        "RenameArtist",
        "RenameFiles",
        "RescanFolders",
        "RetagArtist",
        "RetagFiles",
    }
)
_ACTIVE_COMMAND_STATES = frozenset({"queued", "started"})
_MAX_ROOT_FOLDERS = 100


def _motivo_del_rechazo(response: httpx.Response) -> str:
    try:
        cuerpo = response.json()
    except ValueError:
        return response.text
    if isinstance(cuerpo, list):
        motivos = [
            str(item["errorMessage"]).strip()
            for item in cuerpo
            if isinstance(item, dict) and item.get("errorMessage")
        ]
        if motivos:
            return " ".join((m if m.endswith(".") else f"{m}." for m in motivos))
    return response.text


class LidarrError(Exception):
    pass


class LidarrUnavailable(LidarrError):
    pass


class LidarrServerError(LidarrUnavailable):
    def __init__(self, message: str, *, status: int) -> None:
        super().__init__(message)
        self.status = status


class LidarrAuthError(LidarrError):
    pass


class LidarrBusy(LidarrError, ExpectedStop):
    pass


class LidarrNotFound(LidarrError):
    pass


class ArtistNotInLidarr(LidarrNotFound):
    pass


@dataclass(frozen=True, slots=True)
class LidarrImage:
    cover_type: str
    url: str
    remote_url: str | None = None


@dataclass(frozen=True, slots=True)
class LidarrArtist:
    lidarr_id: int
    mbid: str | None
    name: str
    sort_name: str | None
    path: str | None
    source_path: str | None
    root_folder_source: str | None
    monitored: bool
    overview: str | None
    genres: list[str] = field(default_factory=list)
    images: list[LidarrImage] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class LidarrAlbum:
    lidarr_id: int
    artist_lidarr_id: int
    mbid: str | None
    release_mbid: str | None
    title: str
    release_date: date | None
    year: int | None
    album_type: str | None
    monitored: bool
    overview: str | None
    images: list[LidarrImage] = field(default_factory=list)
    media: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class LidarrTrack:
    lidarr_id: int
    album_lidarr_id: int
    mbid_recording: str | None
    mbid_track: str | None
    title: str
    track_number: str | None
    medium_number: int
    catalog_duration_ms: int | None
    has_file: bool
    track_file_id: int | None


@dataclass(frozen=True, slots=True)
class LidarrTrackFile:
    lidarr_id: int
    album_lidarr_id: int | None
    path: str
    source_path: str
    size: int | None
    quality: str | None
    date_added: datetime | None
    cutoff_not_met: bool | None = None


@dataclass(frozen=True, slots=True)
class LidarrNamingConfig:
    artist_folder_format: str | None
    standard_track_format: str | None
    multi_disc_track_format: str | None
    replace_illegal_characters: bool
    colon_replacement_format: str | int | None
    rename_tracks: bool = False


@dataclass(frozen=True, slots=True)
class LidarrMediaManagementConfig:
    recycle_bin: str | None
    recycle_bin_source: str | None
    recycle_bin_cleanup_days: int | None
    delete_empty_folders: bool
    import_extra_files: bool
    extra_file_extensions: str | None


@dataclass(frozen=True, slots=True)
class LidarrMetadataConfig:
    write_audio_tags: str | None
    scrub_audio_tags: bool | None = None


METADATA_WRITER_FIELDS: dict[str, tuple[str, ...]] = {
    "XbmcMetadata": ("artistMetadata", "albumMetadata", "artistImages", "albumImages"),
    "RoksboxMetadata": ("trackMetadata", "artistImages"),
    "WdtvMetadata": ("trackMetadata",),
}


@dataclass(frozen=True, slots=True)
class LidarrRootFolderInfo:
    lidarr_id: int
    name: str
    path: str
    source_path: str
    accessible: bool | None
    free_space: int | None
    total_space: int | None = None


class LidarrClient:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        retry_backoff_s: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        settings = get_app_settings()
        self._base_url = (base_url or settings.lidarr_url).rstrip("/")
        self._api_key = api_key if api_key is not None else settings.lidarr_api_key
        self._retries = settings.lidarr_retries if retries is None else retries
        self._backoff = (
            settings.lidarr_retry_backoff_s
            if retry_backoff_s is None
            else retry_backoff_s
        )
        self.transport = transport
        self._client = httpx.AsyncClient(
            base_url=f"{self._base_url}{API_PATH}",
            headers={"X-Api-Key": self._api_key},
            timeout=settings.lidarr_timeout_s if timeout is None else timeout,
            **outbound_options(transport),
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    def __repr__(self) -> str:
        return f"<LidarrClient base_url={self._base_url!r}>"

    async def get_system_status(self) -> dict[str, Any]:
        return await self._get("system/status")

    async def get_artists(self) -> list[LidarrArtist]:
        payload = await self._get("artist")
        return [self._parse_artist(item) for item in payload]

    async def get_artist(self, artist_lidarr_id: int) -> LidarrArtist:
        return self._parse_artist(await self._get(f"artist/{artist_lidarr_id}"))

    async def get_album(self, album_lidarr_id: int) -> LidarrAlbum:
        return self._parse_album(await self._get(f"album/{album_lidarr_id}"))

    async def get_albums(self, artist_lidarr_id: int) -> list[LidarrAlbum]:
        payload = await self._get("album", params={"artistId": artist_lidarr_id})
        return [self._parse_album(item) for item in payload]

    async def get_tracks(
        self, artist_lidarr_id: int, album_lidarr_id: int | None = None
    ) -> list[LidarrTrack]:
        params: dict[str, Any] = {"artistId": artist_lidarr_id}
        if album_lidarr_id is not None:
            params["albumId"] = album_lidarr_id
        payload = await self._get("track", params=params)
        return [self._parse_track(item) for item in payload]

    async def get_track_files(self, artist_lidarr_id: int) -> list[LidarrTrackFile]:
        payload = await self._get("trackfile", params={"artistId": artist_lidarr_id})
        return [self._parse_track_file(item) for item in payload]

    async def busy_with(self) -> list[str]:
        payload = await self._get("command")
        if not isinstance(payload, list):
            return []
        return sorted(
            {
                item["name"]
                for item in payload
                if isinstance(item, dict)
                and isinstance(item.get("name"), str)
                and isinstance(item.get("status"), str)
                and (item["name"] in LONG_COMMANDS)
                and (item["status"] in _ACTIVE_COMMAND_STATES)
            }
        )

    async def get_naming_config(self) -> LidarrNamingConfig:
        payload = await self._get("config/naming")
        return LidarrNamingConfig(
            artist_folder_format=payload.get("artistFolderFormat"),
            standard_track_format=payload.get("standardTrackFormat"),
            multi_disc_track_format=payload.get("multiDiscTrackFormat"),
            replace_illegal_characters=_flag(payload, "replaceIllegalCharacters"),
            colon_replacement_format=payload.get("colonReplacementFormat"),
            rename_tracks=_flag(payload, "renameTracks"),
        )

    async def get_media_management_config(self) -> LidarrMediaManagementConfig:
        payload = await self._get("config/mediamanagement")
        papelera = payload.get("recycleBin") or None
        traducida = (
            _safe_remote_path(self._translate(papelera), papelera) if papelera else None
        )
        return LidarrMediaManagementConfig(
            recycle_bin=traducida,
            recycle_bin_source=papelera,
            recycle_bin_cleanup_days=payload.get("recycleBinCleanupDays"),
            delete_empty_folders=_flag(payload, "deleteEmptyFolders"),
            import_extra_files=_flag(payload, "importExtraFiles"),
            extra_file_extensions=payload.get("extraFileExtensions") or None,
        )

    async def update_media_management_config(
        self, cambios: dict[str, Any]
    ) -> LidarrMediaManagementConfig:
        actual = await self._get_object("config/mediamanagement")
        cuerpo = {**actual, **cambios}
        await self._put("config/mediamanagement", cuerpo)
        return await self.get_media_management_config()

    async def get_metadata_config(self) -> LidarrMetadataConfig:
        payload = await self._get_object("config/metadataprovider")
        return LidarrMetadataConfig(
            write_audio_tags=payload.get("writeAudioTags") or None,
            scrub_audio_tags=_flag_or_none(payload.get("scrubAudioTags")),
        )

    async def get_metadata_writers(self) -> dict[str, dict[str, bool]]:
        payload = await self._get("metadata")
        if not isinstance(payload, list):
            raise LidarrError(
                "Lidarr answered metadata with something that is not a list"
            )
        escritores: dict[str, dict[str, bool]] = {}
        for item in payload:
            if not isinstance(item, dict) or item.get("enable") is not True:
                continue
            if not isinstance(item.get("fields") or [], list):
                raise LidarrError(
                    "Lidarr answered metadata with fields that are not a list"
                )
            campos = METADATA_WRITER_FIELDS.get(str(item.get("implementation")))
            if campos is None:
                continue
            valores = {
                campo.get("name"): campo.get("value")
                for campo in item.get("fields") or []
                if isinstance(campo, dict) and isinstance(campo.get("name"), str)
            }
            escritores[str(item["implementation"])] = {
                campo: valores.get(campo) is True for campo in campos
            }
        return escritores

    async def disable_scrub_audio_tags(self) -> LidarrMetadataConfig:
        actual = await self._get_object("config/metadataprovider")
        if actual.get("scrubAudioTags") is False:
            return await self.get_metadata_config()
        await self._put("config/metadataprovider", {**actual, "scrubAudioTags": False})
        quedo = await self.get_metadata_config()
        if quedo.scrub_audio_tags is not False:
            raise LidarrError("Lidarr did not keep Scrub Existing Tags off")
        if quedo.write_audio_tags != (actual.get("writeAudioTags") or None):
            raise LidarrError(
                "Lidarr changed Tag Audio Files with Metadata while turning Scrub Existing Tags off; check it in Lidarr"
            )
        return quedo

    async def sync_audio_tags(self) -> LidarrMetadataConfig:
        actual = await self._get_object("config/metadataprovider")
        if actual.get("writeAudioTags") == "sync":
            return await self.get_metadata_config()
        await self._put("config/metadataprovider", {**actual, "writeAudioTags": "sync"})
        quedo = await self.get_metadata_config()
        if quedo.write_audio_tags != "sync":
            raise LidarrError("Lidarr did not keep Tag Audio Files with Metadata")
        if quedo.scrub_audio_tags != actual.get("scrubAudioTags"):
            raise LidarrError(
                "Lidarr changed Scrub Existing Tags while setting Tag Audio Files with Metadata; check it in Lidarr"
            )
        return quedo

    async def get_root_folders(self) -> list[LidarrRootFolderInfo]:
        payload = await self._get("rootfolder")
        if not isinstance(payload, list):
            raise LidarrError(
                f"Lidarr answered {type(payload).__name__} instead of a list of root folders"
            )
        if len(payload) > _MAX_ROOT_FOLDERS:
            log.warning(
                "Lidarr reported %d root folders; only the first %d are read",
                len(payload),
                _MAX_ROOT_FOLDERS,
            )
            payload = payload[:_MAX_ROOT_FOLDERS]
        raices: list[LidarrRootFolderInfo] = []
        for item in payload:
            if not isinstance(item, dict) or "id" not in item:
                log.warning("Lidarr reported an unusable root folder entry: %r", item)
                continue
            try:
                lidarr_id = int(item["id"])
            except (TypeError, ValueError):
                log.warning("Lidarr root folder has a non numeric id: %r", item["id"])
                continue
            origen = item.get("path") or ""
            traducida = _safe_remote_path(self._translate(origen), origen)
            if traducida is None:
                continue
            raices.append(
                LidarrRootFolderInfo(
                    lidarr_id=lidarr_id,
                    name=item.get("name") or "",
                    path=traducida,
                    source_path=origen,
                    accessible=item.get("accessible"),
                    free_space=_bytes_or_none(item.get("freeSpace")),
                    total_space=_bytes_or_none(item.get("totalSpace")),
                )
            )
        return raices

    async def _get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        circuit = get_circuit(CIRCUIT_NAME)
        last_error: Exception | None = None
        for attempt in range(self._retries + 1):
            try:
                response = await self._client.get(path, params=params)
            except httpx.RequestError as error:
                last_error = error
                log.log(
                    logging.DEBUG if circuit.known_down else logging.WARNING,
                    "GET %s failed: %s: %s",
                    path,
                    type(error).__name__,
                    error,
                )
            else:
                if response.status_code == httpx.codes.UNAUTHORIZED:
                    raise LidarrAuthError(
                        "Lidarr rejected the API key. Check it in Settings, Lidarr."
                    )
                if response.status_code >= httpx.codes.INTERNAL_SERVER_ERROR:
                    last_error = LidarrServerError(
                        f"Lidarr responded {response.status_code} on {path}",
                        status=response.status_code,
                    )
                    log.warning("GET %s -> %d", path, response.status_code)
                elif response.status_code == httpx.codes.NOT_FOUND:
                    log.debug("GET %s -> 404", path)
                    raise LidarrNotFound(f"Lidarr has nothing at {path}")
                elif response.is_error:
                    raise LidarrError(
                        f"Lidarr responded {response.status_code} on {path}"
                    )
                else:
                    log.debug("GET %s -> %d", path, response.status_code)
                    circuit.record_success()
                    return response.json()
            if attempt < self._retries and self._backoff > 0:
                delay = backoff_delay(self._backoff, attempt)
                log.debug("Retry %d of %d in %.1f s", attempt + 1, self._retries, delay)
                await asyncio.sleep(delay)
        circuit.record_failure(str(last_error) if last_error else None)
        raise self._exhausted(path, last_error) from last_error

    def _exhausted(self, path: str, last_error: Exception | None) -> LidarrUnavailable:
        intentos = self._retries + 1
        if isinstance(last_error, LidarrServerError):
            return LidarrServerError(
                f"Lidarr answered with an error ({last_error.status}) on {path}, {intentos} times",
                status=last_error.status,
            )
        return LidarrUnavailable(
            f"Lidarr did not respond after {intentos} attempts on {path}"
        )

    async def _get_object(self, path: str) -> dict[str, Any]:
        payload = await self._get(path)
        if not isinstance(payload, dict):
            raise LidarrError(
                f"Lidarr answered {path} with something that is not its settings"
            )
        return payload

    async def _put(self, path: str, body: dict[str, Any]) -> Any:
        circuit = get_circuit(CIRCUIT_NAME)
        last_error: Exception | None = None
        for attempt in range(self._retries + 1):
            try:
                response = await self._client.put(path, json=body)
            except httpx.RequestError as error:
                last_error = error
                log.warning("PUT %s failed: %s: %s", path, type(error).__name__, error)
            else:
                if response.status_code == httpx.codes.UNAUTHORIZED:
                    raise LidarrAuthError(
                        "Lidarr rejected the API key. Check it in Settings, Lidarr."
                    )
                if response.status_code >= httpx.codes.INTERNAL_SERVER_ERROR:
                    last_error = LidarrServerError(
                        f"Lidarr responded {response.status_code} on {path}",
                        status=response.status_code,
                    )
                    log.warning("PUT %s -> %d", path, response.status_code)
                elif response.is_error:
                    detalle = mask_secrets(_motivo_del_rechazo(response))[:200].strip()
                    raise LidarrError(
                        f"Lidarr rejected the change ({response.status_code})"
                        + (f": {detalle}" if detalle else ".")
                    )
                else:
                    log.info("PUT %s -> %d", path, response.status_code)
                    circuit.record_success()
                    return response.json() if response.content else None
            if attempt < self._retries and self._backoff > 0:
                delay = backoff_delay(self._backoff, attempt)
                log.debug("Retry %d of %d in %.1f s", attempt + 1, self._retries, delay)
                await asyncio.sleep(delay)
        circuit.record_failure(str(last_error) if last_error else None)
        raise self._exhausted(path, last_error) from last_error

    def _translate(self, path: str | None) -> str | None:
        if not path:
            return None
        return translate_from_lidarr(path)

    def _parse_artist(self, item: dict[str, Any]) -> LidarrArtist:
        source_path = item.get("path") or None
        return LidarrArtist(
            lidarr_id=item["id"],
            mbid=item.get("foreignArtistId") or None,
            name=item.get("artistName", ""),
            sort_name=item.get("sortName") or None,
            path=self._translate(source_path),
            source_path=source_path,
            root_folder_source=item.get("rootFolderPath") or None,
            monitored=bool(item.get("monitored", False)),
            overview=item.get("overview") or None,
            genres=list(item.get("genres") or []),
            images=_parse_images(item.get("images")),
        )

    def _parse_album(self, item: dict[str, Any]) -> LidarrAlbum:
        release_date = _parse_date(item.get("releaseDate"))
        return LidarrAlbum(
            lidarr_id=item["id"],
            artist_lidarr_id=item.get("artistId")
            or (item.get("artist") or {}).get("id"),
            mbid=item.get("foreignAlbumId") or None,
            release_mbid=_selected_release_mbid(item.get("releases")),
            title=item.get("title", ""),
            release_date=release_date,
            year=release_date.year if release_date else None,
            album_type=item.get("albumType") or None,
            monitored=bool(item.get("monitored", False)),
            overview=item.get("overview") or None,
            images=_parse_images(item.get("images")),
            media=_parse_media(item.get("media")),
        )

    def _parse_track(self, item: dict[str, Any]) -> LidarrTrack:
        track_file_id = item.get("trackFileId") or None
        number = item.get("trackNumber")
        return LidarrTrack(
            lidarr_id=item["id"],
            album_lidarr_id=item.get("albumId"),
            mbid_recording=item.get("foreignRecordingId") or None,
            mbid_track=item.get("foreignTrackId") or None,
            title=item.get("title", ""),
            track_number=str(number) if number not in (None, "") else None,
            medium_number=_positive_int_or_none(item.get("mediumNumber")) or 1,
            catalog_duration_ms=_as_ms(item.get("duration")),
            has_file=bool(item.get("hasFile", False)),
            track_file_id=track_file_id,
        )

    def _parse_track_file(self, item: dict[str, Any]) -> LidarrTrackFile:
        source_path = item.get("path", "")
        return LidarrTrackFile(
            lidarr_id=item["id"],
            album_lidarr_id=item.get("albumId"),
            path=self._translate(source_path) or "",
            source_path=source_path,
            size=_bytes_or_none(item.get("size")),
            quality=_parse_quality(item.get("quality")),
            date_added=_parse_instant(item.get("dateAdded")),
            cutoff_not_met=_flag_or_none(item.get("qualityCutoffNotMet")),
        )


def _bytes_or_none(valor: Any) -> int | None:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        return None
    return valor


def _positive_int_or_none(valor: Any) -> int | None:
    if isinstance(valor, bool) or not isinstance(valor, int):
        return None
    return valor if 0 < valor <= SQLITE_MAX_INT else None


def _flag_or_none(valor: Any) -> bool | None:
    return valor if isinstance(valor, bool) else None


def _safe_remote_path(traducida: str | None, origen: str) -> str | None:
    if not traducida:
        log.warning("Lidarr reported a path that cannot be used: %r", origen)
        return None
    if "\x00" in traducida:
        log.warning("Lidarr reported a path with a null byte: %r", origen)
        return None
    if not traducida.startswith("/"):
        log.warning("Lidarr reported a path that is not absolute: %r", origen)
        return None
    normalizada = os.path.normpath(traducida)
    if normalizada != traducida.rstrip("/") and normalizada != traducida:
        log.warning(
            "Lidarr path %r was normalised to %r before storing", origen, normalizada
        )
    return normalizada


def _flag(payload: dict[str, Any], name: str) -> bool:
    if name not in payload:
        log.warning(
            "Lidarr did not report %s. It is assumed off, which may be wrong", name
        )
        return False
    return bool(payload[name])


def _parse_images(raw: object) -> list[LidarrImage]:
    if not isinstance(raw, list):
        return []
    images = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        url = entry.get("url")
        if isinstance(url, str) and url:
            remote = entry.get("remoteUrl")
            images.append(
                LidarrImage(
                    cover_type=entry.get("coverType", ""),
                    url=url,
                    remote_url=remote if isinstance(remote, str) else None,
                )
            )
    return images


def _selected_release_mbid(raw: object) -> str | None:
    if not isinstance(raw, list):
        return None
    for entry in raw:
        if isinstance(entry, dict) and entry.get("monitored"):
            return entry.get("foreignReleaseId") or None
    return None


def _parse_quality(raw: object) -> str | None:
    if not isinstance(raw, dict):
        return None
    inner = raw.get("quality")
    if isinstance(inner, dict):
        return inner.get("name") or None
    return None


def _parse_datetime(raw: object) -> datetime | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def _as_ms(value: object) -> int | None:
    if not usable_duration(value):
        return None
    if value > SQLITE_MAX_INT:
        return None
    entero = int(value)
    return entero if entero > 0 else None


def _parse_media(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    media = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        number = _positive_int_or_none(item.get("mediumNumber"))
        if number is None:
            continue
        media.append(
            {
                "number": number,
                "format": item.get("mediumFormat") or None,
                "name": item.get("mediumName") or None,
            }
        )
    return sorted(media, key=lambda item: item["number"])


def _parse_instant(raw: object) -> datetime | None:
    parsed = _parse_datetime(raw)
    if parsed is None or parsed.tzinfo is None:
        return parsed
    try:
        return parsed.astimezone(UTC).replace(tzinfo=None)
    except OverflowError:
        return None


def _parse_date(raw: object) -> date | None:
    parsed = _parse_datetime(raw)
    if parsed is None or parsed.year == 1:
        return None
    return parsed.date()
