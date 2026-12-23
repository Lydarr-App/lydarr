from __future__ import annotations
import asyncio
from typing import Annotated, Any
from fastapi import APIRouter, Body, HTTPException, status
from pydantic import BaseModel, Field, StrictBool, StrictInt, StrictStr, ValidationError
from app.api.deps import Session
from app.clients.lidarr import (
    LidarrAuthError,
    LidarrClient,
    LidarrError,
    LidarrNotFound,
    LidarrServerError,
    LidarrUnavailable,
)
from app.core.red import loopback_hint, public_url
from app.core.registro import acotado, get_logger, mask_secrets
from app.core.settings_store import (
    AppSettings,
    get_app_settings,
    save_app_settings,
    setting_problem,
)
from app.db.models import LidarrConfig
from app.db.session import session_scope
from app.services import credenciales, lidarr_config, presencia, revision_lidarr
from app.services.reciclaje import recycle_roots
from app.services.rutas import (
    PathValidationError,
    lydarr_data_within,
    own_roots,
    pair_for,
    touches_lydarr_data,
    translate_from_lidarr,
    translation_pairs,
    validate_within_root,
)

router = APIRouter(prefix="/lidarr", tags=["lidarr"])
log = get_logger("LidarrClient")


class RootMapping(BaseModel):
    lidarr_id: StrictInt = Field(alias="lidarrId")
    local_path: StrictStr = Field(alias="localPath")


class FoldersBody(BaseModel):
    mappings: list[RootMapping] = []
    own_folders: list[StrictStr] | None = Field(default=None, alias="ownFolders")

    def destinations(self) -> dict[int, str]:
        destinos = {m.lidarr_id: m.local_path for m in self.mappings}
        if len(destinos) != len(self.mappings):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "mappings names the same root folder twice.",
            )
        return destinos


def _montada(ruta: str) -> bool | None:
    hay = presencia.presence(ruta)
    return None if hay is presencia.Presence.UNKNOWN else hay is presencia.Presence.DIR


@router.post("/test", summary="Test the Lidarr connection without saving")
async def test_connection(
    overrides: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    settings = get_app_settings()
    values = overrides or {}
    destinos = _destinos_de_pantalla(values.get("mappings"))
    del_cuerpo = bool(values.get("lidarr_url") or values.get("lidarr_api_key"))
    if del_cuerpo:
        url = str(values.get("lidarr_url") or "").strip().rstrip("/")
        try:
            url = credenciales.unmasked("lidarr_url", url, settings.lidarr_url)
            key = credenciales.secret_for(
                url,
                str(values.get("lidarr_api_key") or "").strip(),
                settings.lidarr_url,
                settings.lidarr_api_key.strip(),
            )
        except credenciales.BorrowedCredential as error:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)
            ) from error
        for campo, valor in (("lidarr_url", url), ("lidarr_api_key", key)):
            problema = setting_problem(campo, valor) if valor.strip() else None
            if problema is not None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problema)
    else:
        url = settings.lidarr_url.strip()
        key = settings.lidarr_api_key.strip()
    if not url or not key:
        return _result(reachable=False, error="Enter the URL and the API key first.")
    pares = None
    if destinos:
        comprobado = await lidarr_config.check_folders(
            await lidarr_config.root_folders(), destinos
        )
        if comprobado.rejection is not None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, comprobado.rejection.reason
            )
        pares = comprobado.pairs
    resultado = await _probar(url, key, pares, settings)
    _registrar_prueba(url, resultado)
    return resultado


def _registrar_prueba(url: str, resultado: dict[str, Any]) -> None:
    direccion = public_url(url)
    if resultado["error"] is None:
        log.info(
            "Test: Lidarr %s answered at %s",
            resultado.get("version") or "(unknown version)",
            direccion,
        )
    else:
        log.warning("Test: Lidarr at %s failed: %s", direccion, resultado["error"])


async def _probar(
    url: str, key: str, pares: list[list[str]] | None, settings: AppSettings
) -> dict[str, Any]:
    client: LidarrClient | None = None
    try:
        client = LidarrClient(base_url=url, api_key=key)
        sistema = await client.get_system_status()
    except LidarrAuthError:
        return _result(
            reachable=True, error="Lidarr answered, but it rejected this API key."
        )
    except LidarrNotFound:
        return _result(
            reachable=False,
            error="Something answered at that address, but it is not a Lidarr API. Check the URL.",
        )
    except LidarrServerError as error:
        return _result(reachable=False, error=str(error))
    except LidarrUnavailable as error:
        return _result(reachable=False, error=str(error) + loopback_hint(url, "Lidarr"))
    except LidarrError as error:
        return _result(reachable=False, error=str(error))
    except Exception as error:
        log.exception("The connection test could not even be attempted")
        return _result(
            reachable=False, error=f"{type(error).__name__}: {mask_secrets(str(error))}"
        )
    finally:
        if client is not None:
            await client.aclose()
    try:
        sample = await _sample_path(url, key, pares)
    except Exception:
        log.exception("The connection worked, but the path sample could not be taken")
        sample = {}
    guardada = (
        url == settings.lidarr_url.strip() and key == settings.lidarr_api_key.strip()
    )
    if guardada:
        setup_read = await lidarr_config.read_now()
        espejo = await lidarr_config.current() if setup_read else None
    else:
        espejo = await _unsaved_mirror(url, key)
        setup_read = espejo is not None
    revision = None
    if espejo is not None:
        async with session_scope() as session:
            revision = review_payload(await revision_lidarr.review_of(session, espejo))
    return _result(
        reachable=True,
        version=sistema.get("version"),
        instance=sistema.get("instanceName") or sistema.get("appName"),
        setup_read=setup_read,
        setup_saved=guardada and setup_read,
        review=revision,
        **sample,
    )


def _mira_la_muestra(origen: str, pares: tuple[tuple[str, str], ...]) -> bool | None:
    par = pair_for(origen, pares)
    if par is None:
        return None
    destino = translate_from_lidarr(origen, pairs=(par,))
    if touches_lydarr_data(par[1]) or lydarr_data_within(destino) is not None:
        return None
    try:
        validate_within_root(destino, root=par[1])
    except PathValidationError:
        return None
    return _montada(destino)


def _destinos_de_pantalla(crudos: Any) -> dict[int, str]:
    if crudos is None:
        return {}
    try:
        return FoldersBody.model_validate({"mappings": crudos}).destinations()
    except ValidationError as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "mappings must be a list of {lidarrId, localPath}, one per root folder.",
        ) from error


async def _unsaved_mirror(url: str, key: str) -> LidarrConfig | None:
    try:
        async with LidarrClient(
            base_url=url,
            api_key=key,
            timeout=lidarr_config.READ_NOW_TIMEOUT_S,
            retries=0,
            retry_backoff_s=0,
        ) as client:
            return await lidarr_config.unsaved_mirror(client)
    except Exception:
        log.exception("The connection worked, but Lidarr's settings could not be read")
        return None


MAX_SAMPLES = 500
MAX_PATH_CHARS = 4096


def _recortada(ruta: str) -> str:
    if len(ruta) <= MAX_PATH_CHARS:
        return ruta
    return ruta[:MAX_PATH_CHARS] + f"… (+{len(ruta) - MAX_PATH_CHARS} chars)"


async def _sample_path(
    url: str, key: str, pares: list[list[str]] | None = None
) -> dict[str, Any]:
    client: LidarrClient | None = None
    try:
        client = LidarrClient(base_url=url, api_key=key)
        artists = await client.get_artists()
    except LidarrError:
        return {}
    except Exception:
        log.exception("The sample path could not be worked out")
        return {}
    finally:
        if client is not None:
            await client.aclose()
    por_raiz: dict[str, str] = {}
    for artist in artists:
        if not artist.source_path:
            continue
        raiz = artist.root_folder_source or ""
        por_raiz.setdefault(raiz, artist.source_path)
    if not por_raiz:
        return {"artists": len(artists)}
    traduccion = (
        tuple(((str(o), str(d)) for o, d in pares)) if pares else translation_pairs()
    )
    muestras = []
    for raiz, origen in sorted(por_raiz.items())[:MAX_SAMPLES]:
        destino = translate_from_lidarr(origen, pairs=traduccion)
        try:
            existe = await asyncio.to_thread(_mira_la_muestra, origen, traduccion)
        except OSError as error:
            log.warning(
                "Root %s could not be probed: %s",
                raiz or "(none)",
                type(error).__name__,
            )
            existe = None
        muestras.append(
            {
                "root": _recortada(raiz) or None,
                "lidarr_path": _recortada(origen),
                "local_path": _recortada(destino),
                "exists": existe,
            }
        )
    return {"samples": muestras, "artists": len(artists)}


def _result(
    *, reachable: bool, error: str | None = None, **extra: Any
) -> dict[str, Any]:
    return {
        "reachable": reachable,
        "authenticated": reachable and error is None,
        "error": error,
        "version": None,
        "instance": None,
        "samples": [],
        "setup_read": None,
        "setup_saved": False,
        "artists": None,
        "review": None,
        **extra,
    }


@router.get("/root-folders", summary="Lidarr root folders, as Lydarr sees them")
async def list_root_folders() -> dict[str, Any]:
    filas = await lidarr_config.root_folders()
    raices: list[dict[str, Any]] = []
    for fila in filas:
        montada: bool | None = None
        if fila.path:
            montada = await asyncio.to_thread(_montada, fila.path)
        raices.append(
            {
                "lidarrId": fila.lidarr_id,
                "name": fila.name,
                "lidarrPath": fila.source_path,
                "localPath": fila.path,
                "resolved": fila.path is not None,
                "mounted": montada,
                "fetchedAt": fila.fetched_at,
            }
        )
    propias = []
    for ruta in own_roots():
        propias.append(
            {"path": ruta, "mounted": await asyncio.to_thread(_montada, ruta)}
        )
    return {
        "rootFolders": raices,
        "ownFolders": propias,
        "recycleFolder": ", ".join((str(ruta) for ruta in recycle_roots())),
        "pathMappings": [
            {"lidarrPath": origen, "localPath": destino}
            for origen, destino in translation_pairs()
        ],
    }


@router.put(
    "/root-folders", summary="Say where Lydarr sees the root folders, and your own"
)
async def save_folders(body: FoldersBody) -> dict[str, Any]:
    destinos = body.destinations()
    filas = await lidarr_config.root_folders()
    comprobado = await lidarr_config.check_folders(filas, destinos, body.own_folders)
    problema = comprobado.rejection
    if problema is not None:
        codigo = {
            "unknown": status.HTTP_404_NOT_FOUND,
            "invalid": status.HTTP_400_BAD_REQUEST,
            "missing": status.HTTP_400_BAD_REQUEST,
            "taken": status.HTTP_409_CONFLICT,
        }[problema.kind]
        raise HTTPException(codigo, problema.reason)
    cambios: dict[str, Any] = {}
    if destinos:
        cambios["path_mappings"] = comprobado.pairs
    if comprobado.own_folders is not None:
        cambios["own_root_folders"] = comprobado.own_folders
    async with session_scope() as session:
        try:
            await save_app_settings(session, cambios)
        except ValueError as error:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    if destinos:
        cambiadas = await lidarr_config.resolve_stored_roots()
        log.info(
            "Root folders set by the user (%d row(s) re-resolved): %s",
            cambiadas,
            ", ".join(
                (
                    f"{fila.source_path!r} -> {fila.path!r}"
                    for fila in comprobado.rows
                    if fila.lidarr_id in destinos
                )
            ),
        )
    if comprobado.own_folders is not None:
        log.info(
            "Own music folders set by the user: %s", comprobado.own_folders or "none"
        )
    return await list_root_folders()


@router.get("/review", summary="How Lidarr is set up, with advice")
async def lidarr_review(session: Session) -> dict[str, Any]:
    return review_payload(await revision_lidarr.review(session))


def review_payload(revisiones: list[revision_lidarr.Check]) -> dict[str, Any]:
    return {
        "checks": [
            {
                "key": item.key,
                "verdict": str(item.verdict),
                "summary": item.summary,
                "detail": item.detail,
                "fixable": item.fixable,
                "current": item.current,
                "if_left": item.if_left,
            }
            for item in revisiones
        ],
        "attention": sum(
            (
                1
                for item in revisiones
                if item.verdict == revision_lidarr.Verdict.ATTENTION
            )
        ),
        "unknown": sum(
            (
                1
                for item in revisiones
                if item.verdict == revision_lidarr.Verdict.UNKNOWN
            )
        ),
    }


async def _apply(fix, session: Session, what: str) -> dict[str, Any]:
    client = LidarrClient()
    try:
        await fix(client)
    except revision_lidarr.FixError as error:
        _log_fix_failed(what, error)
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except LidarrError as error:
        _log_fix_failed(what, error)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    else:
        try:
            await lidarr_config.refresh(client)
        except Exception:
            log.exception("The change was applied, but re-reading Lidarr failed")
    finally:
        await client.aclose()
    await revision_lidarr.report(session, detection=False)
    await session.commit()
    return await lidarr_review(session)


def _log_fix_failed(what: str, error: Exception) -> None:
    log.warning("Could not %s in Lidarr: %s", what, acotado(str(error)))


@router.post(
    "/review/extra-file-extensions",
    summary="Remove lrc from Lidarr's extra file extensions",
)
async def fix_extra_file_extensions(session: Session) -> dict[str, Any]:
    return await _apply(
        revision_lidarr.fix_extra_extensions,
        session,
        "remove lrc from the extra file extensions",
    )


@router.post(
    "/review/scrub-audio-tags", summary="Turn off Scrub Existing Tags in Lidarr"
)
async def fix_scrub_audio_tags(session: Session) -> dict[str, Any]:
    return await _apply(
        revision_lidarr.fix_scrub_audio_tags, session, "turn off Scrub Existing Tags"
    )


@router.post(
    "/review/delete-empty-folders", summary="Turn on Delete empty folders in Lidarr"
)
async def fix_delete_empty_folders(session: Session) -> dict[str, Any]:
    return await _apply(
        revision_lidarr.fix_delete_empty_folders,
        session,
        "turn on Delete empty folders",
    )


@router.post(
    "/review/write-audio-tags",
    summary="Set Tag Audio Files with Metadata to sync in Lidarr",
)
async def fix_write_audio_tags(
    session: Session, confirm: Annotated[StrictBool, Body(embed=True)] = False
) -> dict[str, Any]:
    if confirm is not True:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "This rewrites the tags of every file Lidarr has and cannot be undone. Send confirm: true to go ahead. Nothing was changed.",
        )
    return await _apply(
        revision_lidarr.fix_write_audio_tags,
        session,
        "set Tag Audio Files with Metadata to sync",
    )


@router.post("/review/recycle-bin", summary="Set Lidarr's recycle bin")
async def fix_recycle_bin(
    session: Session, path: Annotated[str, Body(embed=True)]
) -> dict[str, Any]:

    async def aplicar(client: LidarrClient) -> None:
        await revision_lidarr.fix_recycle_bin(client, path)

    return await _apply(aplicar, session, "set the recycle bin")
