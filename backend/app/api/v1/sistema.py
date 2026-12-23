from __future__ import annotations
import asyncio
import platform
import sqlite3
import subprocess
import time
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any, Literal, get_args, get_type_hints
from fastapi import (
    APIRouter,
    Body,
    Cookie,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from app import __version__
from app.api.deps import (
    MAX_DAYS,
    Pagination,
    Session,
    masked,
    new_secret,
    page_head,
    pct,
)
from app.api.sesion import set_session_cookie
from app.clients.lidarr import CIRCUIT_NAME as lidarr_circuit_name
from app.core.autenticacion import (
    COOKIE_NAME,
    hash_password,
    read_session,
    verify_password,
)
from app.core.circuito import all_circuits
from app.core.config import get_settings
from app.core.planificador import (
    MANUAL_DESCRIPTIONS,
    MANUAL_SUMMARIES,
    build_schedule,
    get_scheduler,
)
from app.core.red import NetworkError, is_local, network_list, parse_network
from app.core.registro import configure_logging, get_logger
from app.core.settings_store import (
    HOST_FIELDS,
    MASKED_IN_API,
    MESSAGE_ACCESS_FELL_BACK,
    MESSAGE_BIND_ADDRESS_FELL_BACK,
    AppSettings,
    audio_extensions_fell_back_on_load,
    audio_extensions_ignored_on_load,
    audio_extensions_notice,
    get_app_settings,
    host_config_path,
    is_configured,
    load_app_settings,
    save_app_settings,
    save_host_settings,
)
from app.db.base import RowId, utcnow
from app.db.enums import (
    ON_DISK,
    ActionType,
    CatalogStatus,
    EntityType,
    MessageLevel,
    RunStatus,
)
from app.db.models import ActionLog, ApiUsage, File, Lyrics, Message, Task
from app.db.models.lyrics import awaiting_decision
from app.db.session import session_scope
from app.processes import p1_sincronizacion, p2_escaneo, p3_reconciliacion, p6_escritura
from app.processes import p7_mantenimiento as p7
from app.services import (
    acceso,
    avisos_plex,
    carpetas_vacias,
    credenciales,
    historial,
    lidarr_config,
    nivel_elevado,
    primera_partida,
    reinicio,
    revision_lidarr,
)
from app.services.actualizacion import current_release, last_failure
from app.services.avisos_raices import report_discarded_roots
from app.services.duplicados import reported_groups
from app.services.historial import record_action
from app.services.lidarr_config import root_folders
from app.services.mensajes import clear_message, message_detail, raise_message
from app.services.pasadas import TASK_REFRESH
from app.services.problemas import problem_files_condition
from app.services.reciclaje import recycle_roots
from app.services.tareas import (
    TaskBusy,
    lock_is_live,
    lock_is_live_clause,
    max_pass_lifetime,
    progress_for,
)

router = APIRouter(tags=["system"])
log = get_logger("Api")
_STARTED_AT = utcnow()
_STARTED_MONOTONIC = time.monotonic()
_ESPERA = {
    primera_partida.NEEDS_LIDARR: "This task waits for the Lidarr connection. Set it up first in Settings, Lidarr.",
    primera_partida.NEEDS_MUSIC: "This task waits until Lydarr can see your music. Check the root folders in Settings, Lidarr.",
}
_RUNNERS = {
    p1_sincronizacion.TASK_NAME: p1_sincronizacion.sync_catalog,
    p2_escaneo.TASK_NAME: p2_escaneo.scan_library,
    p3_reconciliacion.TASK_NAME: p3_reconciliacion.reconcile,
    p6_escritura.TASK_NAME: p6_escritura.write_pending,
    p6_escritura.TASK_EMBEDDED: p6_escritura.apply_embedded_lyrics,
    avisos_plex.TASK_NAME: avisos_plex.notify_plex,
    p7.TASK_RETRY_LYRICS: p7.retry_lyrics,
    p7.TASK_ORPHAN_LYRICS: p7.recycle_orphan_lyrics,
    p7.TASK_VALIDATE_LRC: p7.validate_lrc_files,
    p7.TASK_DECATALOGED: p7.handle_decataloged,
    p7.TASK_STATE_RECONCILE: p7.reconcile_state,
    p7.TASK_CLEAN_RECYCLE: p7.clean_recycle,
    p7.TASK_CLEAN_ARTWORK: p7.clean_artwork_cache,
    p7.TASK_BACKUP: p7.backup_database,
    p7.TASK_COVERAGE: p7.capture_coverage,
    p7.TASK_PURGE: p7.purge_old_records,
    p7.TASK_CLEANUP: p7.cleanup,
    p7.TASK_UPDATE_CHECK: p7.check_updates,
    p7.TASK_REFRESH_METADATA: p7.refresh_metadata,
    p7.TASK_LIDARR_HEALTH: p7.check_lidarr,
    p7.TASK_LOG_LEVEL: p7.enforce_log_level,
}


@router.get("/health", summary="Version, Lidarr status and counts")
async def health(session: Session) -> dict[str, Any]:
    lidarr = all_circuits().get(lidarr_circuit_name)
    unreachable = lidarr is not None and (not lidarr.is_closed)
    return {
        "configured": is_configured(),
        "degraded": not is_configured() or unreachable,
        "lidarr_reachable": not unreachable,
        "version": __version__,
        "timezone": get_settings().tz,
        "instance_name": get_app_settings().instance_name,
        "time_format": get_app_settings().time_format,
        "relative_dates": get_app_settings().relative_dates,
        "show_hidden": get_settings().show_hidden,
        "recycle_enabled": get_app_settings().recycle_enabled,
        "counts": await _badge_counts(session),
        "running_tasks": await _running_tasks(session),
        "action_timeout_ms": max_pass_lifetime() // timedelta(milliseconds=1),
        "circuits": {
            name: {
                "state": breaker.state,
                "consecutive_failures": breaker.consecutive_failures,
                "rate_limited": breaker.rate_limited_count,
                "seconds_until_probe": round(breaker.seconds_until_probe),
                "last_failure": breaker.last_failure,
            }
            for name, breaker in all_circuits().items()
        },
    }


async def _running_tasks(session: Session) -> list[str]:
    rows = await session.scalars(select(Task.name).where(lock_is_live_clause()))
    return sorted(rows)


async def _badge_counts(session: Session) -> dict[str, int]:
    uncataloged = await session.scalar(
        select(func.count())
        .select_from(File)
        .where(
            File.catalog_status == CatalogStatus.UNCATALOGED, File.status.in_(ON_DISK)
        )
    )
    review = await session.scalar(
        select(func.count()).select_from(Lyrics).where(awaiting_decision())
    )
    messages = await session.scalar(
        select(func.count()).select_from(Message).where(Message.read_at.is_(None))
    )
    niveles = list(
        await session.scalars(select(Message.level).where(Message.read_at.is_(None)))
    )
    peor = _worst_level(niveles)
    problems = await session.scalar(
        select(func.count()).select_from(File).where(problem_files_condition())
    )
    duplicated = sum(
        (len(copies) for _hash, copies, _verdict in await reported_groups(session))
    )
    empty_folders = len(await carpetas_vacias.pending(session))
    return {
        "uncataloged": uncataloged or 0,
        "review": review or 0,
        "messages": messages or 0,
        "messages_level": peor,
        "problems": (problems or 0) + duplicated,
        "empty_folders": empty_folders,
    }


@router.get("/tasks", summary="Tasks and their last run")
async def list_tasks(session: Session) -> dict[str, Any]:
    stored = {row.name: row for row in await session.scalars(select(Task))}
    jobs = {job.id: job for job in get_scheduler().jobs}
    ver_internas = get_settings().show_hidden
    items = []
    for task in build_schedule():
        if task.internal and (not ver_internas):
            continue
        row = stored.get(task.name)
        job = jobs.get(task.name)
        items.append(
            {
                "name": task.name,
                "description": task.description,
                "summary": task.summary,
                "interval_seconds": task.interval_seconds,
                "cron": task.cron,
                "enabled": task.enabled,
                "allowed_by_environment": task.allowed_by_environment,
                "manual_only": task.manual_only,
                "internal": task.internal,
                "waiting_for": task.waiting_for,
                "undecided": task.undecided,
                "process": task.process if ver_internas else "",
                "parent": None,
                "every_days": None,
                "setting_key": task.setting_key,
                "last_run_at": row.last_run_at if row else None,
                "last_finished_at": row.last_finished_at if row else None,
                "last_status": row.last_status if row else None,
                "last_message": row.last_message if row else None,
                "last_detail": row.last_detail if row else None,
                "running": bool(row) and lock_is_live(row),
                "progress": _progress(task.name),
                "can_run": task.name in _RUNNERS,
                "next_run_at": get_scheduler().next_run_at(task.name) if job else None,
            }
        )
    programadas = {task.name for task in build_schedule()}
    sueltas = sorted(set(stored) - programadas - _ABSORBIDAS)
    if ver_internas:
        sueltas = [*_SUBTAREAS, *sueltas]
    for name in sueltas:
        row = stored.get(name)
        items.append(
            {
                "name": name,
                "description": MANUAL_DESCRIPTIONS.get(name, name),
                "summary": MANUAL_SUMMARIES.get(name, ""),
                "interval_seconds": None,
                "cron": None,
                "enabled": name not in get_app_settings().disabled_tasks
                if name in _SUBTAREAS
                else True,
                "allowed_by_environment": _entorno_admite(_SUBTAREAS[name][0])
                if name in _SUBTAREAS
                else True,
                "manual_only": name not in _SUBTAREAS,
                "internal": name == TASK_REFRESH,
                "process": "",
                "parent": _SUBTAREAS[name][0] if name in _SUBTAREAS else None,
                "every_days": getattr(get_app_settings(), _SUBTAREAS[name][1], 1)
                if name in _SUBTAREAS
                else None,
                "setting_key": _SUBTAREAS[name][1] if name in _SUBTAREAS else None,
                "last_run_at": row.last_run_at if row else None,
                "last_finished_at": row.last_finished_at if row else None,
                "last_status": row.last_status if row else None,
                "last_message": row.last_message if row else None,
                "last_detail": row.last_detail if row else None,
                "running": bool(row) and lock_is_live(row),
                "progress": _progress(name),
                "can_run": name in _RUNNERS,
                "next_run_at": get_scheduler().next_run_from(
                    _SUBTAREAS[name][0],
                    p7.subtask_due_at(name, row.last_run_at if row else None),
                )
                if name in _SUBTAREAS and name not in get_app_settings().disabled_tasks
                else None,
            }
        )
    ordenado: list[dict[str, Any]] = []
    por_madre: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        if item.get("parent"):
            por_madre.setdefault(item["parent"], []).append(item)
    for item in items:
        if item.get("parent"):
            continue
        ordenado.append(item)
        hijas = por_madre.pop(item["name"], [])
        orden = list(_SUBTAREAS)
        hijas.sort(key=lambda h: orden.index(h["name"]))
        ordenado.extend(hijas)
    for restantes in por_madre.values():
        ordenado.extend(restantes)
    return {"items": ordenado}


def _interruptor(changes: dict[str, Any]) -> bool:
    valor = changes["enabled"]
    if not isinstance(valor, bool):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "enabled must be true or false."
        )
    return valor


async def _guardar(updates: dict[str, Any]) -> None:
    try:
        async with session_scope() as writable:
            await save_app_settings(writable, updates)
    except ValueError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error


def _entorno_admite(name: str) -> bool:
    tarea = next((item for item in build_schedule() if item.name == name), None)
    return tarea is not None and tarea.allowed_by_environment


_SUBTAREAS = p7.SUBTASKS
_ABSORBIDAS = frozenset(_SUBTAREAS)


@router.patch("/tasks/{name}", summary="Turn a task on or off, or reschedule it")
async def update_task(
    name: str, session: Session, changes: Annotated[dict[str, Any], Body()]
) -> dict[str, Any]:
    if name in _SUBTAREAS:
        return await _update_subtask(name, changes)
    task = next((item for item in build_schedule() if item.name == name), None)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown task")
    if task.internal:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"{task.description} keeps Lydarr running and cannot be changed.",
        )
    updates: dict[str, Any] = {}
    if "schedule" in changes:
        if task.manual_only or task.setting_key is None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "This task has no schedule: it only runs when you ask it to.",
            )
        raw = changes["schedule"]
        updates[task.setting_key] = str(raw).strip() if task.cron is not None else raw
    if "enabled" in changes:
        updates["disabled_tasks"] = _toggle(name, changes)
        if task.requires_choice:
            updates["find_lyrics_decided"] = True
    if updates:
        await _guardar(updates)
        get_scheduler().reload()
        log.info("Task %s updated: %s", name, ", ".join(updates))
    del session
    return {"task": name, "updated": sorted(updates)}


def _worst_level(niveles: list[Any]) -> str | None:
    orden = {MessageLevel.INFO: 1, MessageLevel.WARNING: 2, MessageLevel.ERROR: 3}
    peor: str | None = None
    puntaje = 0
    for nivel in niveles:
        actual = orden.get(nivel, 0)
        if actual > puntaje:
            puntaje = actual
            peor = str(getattr(nivel, "value", nivel))
    return peor


def _toggle(name: str, changes: dict[str, Any]) -> tuple[str, ...]:
    apagadas = set(get_app_settings().disabled_tasks)
    if _interruptor(changes):
        apagadas.discard(name)
    else:
        apagadas.add(name)
    return tuple(sorted(apagadas))


async def _update_subtask(name: str, changes: dict[str, Any]) -> dict[str, Any]:
    parent, clave_cadencia = _SUBTAREAS[name]
    updates: dict[str, Any] = {}
    if "schedule" in changes:
        updates[clave_cadencia] = changes["schedule"]
    if "enabled" in changes:
        updates["disabled_tasks"] = _toggle(name, changes)
    if not updates:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nothing to change.")
    await _guardar(updates)
    log.info("Subtask %s of %s updated: %s", name, parent, ", ".join(updates))
    return {"name": name, "parent": parent, **updates}


@router.post("/tasks/{name}/run", summary="Run a task now and wait for it")
async def run_task(name: str) -> dict[str, Any]:
    runner = _RUNNERS.get(name)
    if runner is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown task")
    espera = next(
        (tarea.waiting_for for tarea in build_schedule() if tarea.name == name), None
    )
    if espera is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, _ESPERA[espera])
    log.info("Manual run of task %s", name)
    try:
        result = await runner()
    except TaskBusy as error:
        log.warning("Task %s is already running", name)
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    return {
        "task": name,
        "status": getattr(result, "status", None),
        "message": getattr(result, "message", None),
    }


@router.post(
    "/scan/accept-missing",
    summary="Rescan accepting the missing files the threshold held back",
)
async def accept_missing_files() -> dict[str, Any]:
    log.warning("User accepted the missing files; rescanning without the threshold")
    try:
        result = await p2_escaneo.scan_library(accept_missing=True)
    except TaskBusy as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    return {
        "status": result.status.value,
        "files_seen": result.files_seen,
        "files_missing": result.files_missing,
        "message": result.message,
    }


@router.post("/reconcile/confirm-migration", summary="Apply a path migration")
async def confirm_path_migration(session: Session) -> dict[str, Any]:
    log.warning("User confirmed the path migration")
    try:
        result = await p3_reconciliacion.reconcile(confirm_migration=True)
    except TaskBusy as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    previo = await message_detail(session, p3_reconciliacion.MESSAGE_PATH_MIGRATION)
    ya_no_hace_falta = (
        result.status is RunStatus.COMPLETE
        and (not result.needs_confirmation)
        and (result.scope == (previo or {}).get("scope"))
    )
    if ya_no_hace_falta:
        await clear_message(session, p3_reconciliacion.MESSAGE_PATH_MIGRATION)
        await session.commit()
    return {
        "status": result.status.value,
        "moved": result.moved,
        "pending": not ya_no_hace_falta,
        "lyrics": result.migration_lyrics_moved,
        "message": result.message,
    }


@router.get("/messages", summary="Active messages")
async def list_messages(session: Session) -> dict[str, Any]:
    rows = list(
        await session.scalars(select(Message).order_by(Message.updated_at.desc()))
    )
    return {
        "items": [
            {
                "id": row.id,
                "key": row.key,
                "level": row.level,
                "detail": row.detail,
                "since": row.created_at,
                "last_seen": row.updated_at,
                "occurrences": row.occurrences,
                "read_at": row.read_at,
            }
            for row in rows
        ],
        "unread": sum((1 for row in rows if row.read_at is None)),
    }


@router.delete("/messages/{message_id}", summary="Dismiss one message")
async def mark_message_read(message_id: RowId, session: Session) -> dict[str, Any]:
    row = await session.get(Message, message_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    await _record_read(session, row)
    await session.commit()
    return {"read": [message_id]}


@router.delete("/messages", summary="Dismiss all messages")
async def mark_all_messages_read(session: Session) -> dict[str, Any]:
    rows = list(await session.scalars(select(Message).where(Message.read_at.is_(None))))
    for row in rows:
        await _record_read(session, row)
    await session.commit()
    return {"read": [row.id for row in rows]}


async def _record_read(session: Session, row: Message) -> None:
    if row.read_at is not None:
        return
    row.read_at = utcnow()
    await record_action(
        session,
        ActionType.MESSAGE_READ,
        entity_type=EntityType.MESSAGE,
        entity_id=row.id,
        detail={"key": row.key, "level": str(row.level)},
    )


def _consulta_historial(
    action: str | None, kind: Literal["changes", "routine"] | None
) -> tuple[Any, Any]:
    rutina = [item.value for item in historial.ROUTINE]
    query = select(ActionLog).order_by(
        ActionLog.occurred_at.desc(), ActionLog.id.desc()
    )
    counter = select(func.count()).select_from(ActionLog)
    if action:
        query = query.where(ActionLog.action == action)
        counter = counter.where(ActionLog.action == action)
    if kind == "changes":
        query = query.where(ActionLog.action.not_in(rutina))
        counter = counter.where(ActionLog.action.not_in(rutina))
    elif kind == "routine":
        query = query.where(ActionLog.action.in_(rutina))
        counter = counter.where(ActionLog.action.in_(rutina))
    return (query, counter)


async def _filas_del_historial(
    session: Session, rows: list[ActionLog]
) -> list[dict[str, Any]]:
    nombres = await historial.targets(session, rows)
    return [
        {
            "id": row.id,
            "occurred_at": row.occurred_at,
            "action": row.action,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "target": nombres.get(row.id),
            "detail": row.detail,
        }
        for row in rows
    ]


@router.get("/history", summary="Action history")
async def list_history(
    session: Session,
    page: Pagination,
    action: str | None = None,
    kind: Literal["changes", "routine"] | None = None,
) -> dict[str, Any]:
    query, counter = _consulta_historial(action, kind)
    total = await session.scalar(counter)
    rows = list(await session.scalars(query.limit(page.limit).offset(page.offset)))
    acciones = await session.execute(
        select(ActionLog.action, func.count())
        .group_by(ActionLog.action)
        .order_by(ActionLog.action)
    )
    return {
        **page_head(total, page),
        "retention_days": get_app_settings().action_log_retention_days,
        "actions": [
            {"action": accion, "count": cuantas, "routine": accion in historial.ROUTINE}
            for accion, cuantas in acciones
        ],
        "items": await _filas_del_historial(session, rows),
    }


@router.get("/history/export", summary="Export the action history")
async def export_history(
    session: Session,
    action: str | None = None,
    kind: Literal["changes", "routine"] | None = None,
) -> dict[str, Any]:
    query, _ = _consulta_historial(action, kind)
    rows = list(await session.scalars(query))
    return {"items": await _filas_del_historial(session, rows)}


AUDIO_EXTENSIONS_IGNORED = "audio_extensions_ignored"


@router.get(
    "/settings",
    summary="Settings; the password hash, the cookie secret and third-party credentials are masked",
)
async def read_settings(request: Request) -> dict[str, Any]:
    settings = get_app_settings()
    data: dict[str, Any] = {}
    for key in settings.__dataclass_fields__:
        if key in HOST_FIELDS:
            continue
        value = getattr(settings, key)
        data[key] = (
            masked(value) if key in MASKED_IN_API else credenciales.masked(key, value)
        )
    fuera = audio_extensions_ignored_on_load() or audio_extensions_fell_back_on_load()
    data[AUDIO_EXTENSIONS_IGNORED] = audio_extensions_notice(fuera)["ignored"]
    return data


@router.post(
    "/settings/api-key/regenerate", summary="Replace the API key with a new one"
)
async def regenerate_api_key(session: Session) -> dict[str, Any]:
    return await _regenerar(session, "api_key", ActionType.API_KEY_REGENERATED)


@router.post(
    "/settings/webhook-token/regenerate",
    summary="Replace the Lidarr webhook token with a new one",
)
async def regenerate_webhook_token(session: Session) -> dict[str, Any]:
    return await _regenerar(
        session, "webhook_token", ActionType.WEBHOOK_TOKEN_REGENERATED
    )


@router.post(
    "/settings/sign-in/remove",
    summary="Remove the username and password of the web interface",
)
async def remove_sign_in(session: Session) -> dict[str, Any]:
    settings = get_app_settings()
    if settings.auth_method == "always":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Lydarr asks for a password always, so removing it would lock everyone out. Set Authentication Required to Except on your networks first.",
        )
    if not settings.auth_username and (not settings.auth_password_hash):
        return {"removed": False}
    await _guardar_y_anotar(
        session,
        {
            "auth_username": "",
            "auth_password_hash": "",
            "auth_secret": new_secret("auth_secret"),
        },
        ActionType.SIGN_IN_REMOVED,
    )
    log.warning("The username and password of the web interface were removed")
    return {"removed": True}


async def _regenerar(
    session: Session, campo: str, accion: ActionType
) -> dict[str, Any]:
    nueva = new_secret(campo)
    await _guardar_y_anotar(session, {campo: nueva}, accion)
    log.warning("%s regenerated from the interface", _NOMBRE_DE_CREDENCIAL[campo])
    return {campo: nueva}


async def _guardar_y_anotar(
    session: Session, cambios: dict[str, Any], accion: ActionType
) -> None:
    del_archivo = {k: v for k, v in cambios.items() if k in HOST_FIELDS}
    anteriores = {k: getattr(get_app_settings(), k) for k in del_archivo}
    try:
        if del_archivo:
            await save_host_settings(del_archivo)
        resto = {k: v for k, v in cambios.items() if k not in HOST_FIELDS}
        if resto:
            await save_app_settings(session, resto)
        await record_action(session, accion, detail={})
        await session.commit()
    except Exception:
        await session.rollback()
        if del_archivo:
            try:
                await save_host_settings(anteriores)
            except Exception:
                log.exception("Could not put the previous value back in config.xml")
        try:
            async with session_scope() as limpia:
                await load_app_settings(limpia)
        except Exception:
            log.exception("Could not reload the settings after a failed change")
        raise


_NOMBRE_DE_CREDENCIAL = {"api_key": "API key", "webhook_token": "Webhook token"}


@router.put("/settings", summary="Save settings")
async def update_settings(
    session: Session,
    changes: Annotated[dict[str, Any], Body()],
    request: Request,
    response: Response,
    session_cookie: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> dict[str, Any]:
    clean = {
        key: value
        for key, value in changes.items()
        if not (key in MASKED_IN_API and isinstance(value, str) and ("•" in value))
    }
    try:
        clean = credenciales.unmask_changes(clean, get_app_settings())
    except credenciales.BorrowedCredential as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    password = clean.pop("auth_password", None)
    confirmation = clean.pop("auth_password_confirm", None)
    if isinstance(password, str) and password.strip():
        if password != confirmation:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "The two passwords do not match."
            )
        anterior = get_app_settings().auth_password_hash
        misma = bool(anterior) and await asyncio.to_thread(
            verify_password, password, anterior
        )
        if not misma:
            clean["auth_password_hash"] = await asyncio.to_thread(
                hash_password, password
            )
            clean["auth_secret"] = new_secret("auth_secret")
    _check_access(clean, request)
    secreto_anterior = get_app_settings().auth_secret
    try:
        await save_app_settings(session, clean)
    except ValueError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    await session.commit()
    if "auth_secret" in clean and session_cookie:
        quien = read_session(session_cookie, secreto_anterior)
        if quien is not None:
            set_session_cookie(response, request, quien, get_app_settings())
    configure_logging()
    get_scheduler().reload()
    if clean.keys() & {"lidarr_url", "lidarr_api_key"}:
        await lidarr_config.read_now()
    if "embedded_lyrics" in clean:
        await revision_lidarr.report(session, detection=False)
        await session.commit()
    if clean.keys() & {"path_mappings", "own_root_folders"}:
        await report_discarded_roots(session)
        await session.commit()
    log.info("Settings updated: %s", ", ".join(sorted(clean)) or "none")
    return await read_settings(request)


async def _retira_lo_guardado_del_aviso_de_acceso(
    session: Session, guardados: set[str]
) -> None:
    detalle = await message_detail(session, MESSAGE_ACCESS_FELL_BACK)
    if not detalle:
        return
    caidos = [c for c in detalle.get("fell_back", []) if c not in guardados]
    if not caidos:
        await clear_message(session, MESSAGE_ACCESS_FELL_BACK)
    elif len(caidos) < len(detalle.get("fell_back", [])):
        await raise_message(
            session,
            MESSAGE_ACCESS_FELL_BACK,
            level=MessageLevel.ERROR,
            detail={"fell_back": caidos},
            detection=False,
        )


def _puerto_en_marcha(request: Request) -> int | None:
    servidor = request.scope.get("server")
    return int(servidor[1]) if servidor and servidor[1] else None


def _restart_state(request: Request) -> dict[str, Any]:
    puerto = _puerto_en_marcha(request)
    return {
        "supervisor": reinicio.supervisor(),
        "container": reinicio.in_container(),
        "running": reinicio.running_values(puerto),
        "pending": reinicio.pending_restart(puerto),
        "started_at": _STARTED_AT,
    }


def _host_config(request: Request) -> dict[str, Any]:
    settings = get_app_settings()
    data: dict[str, Any] = {key: getattr(settings, key) for key in sorted(HOST_FIELDS)}
    data["config_xml"] = str(host_config_path())
    data["restart"] = _restart_state(request)
    return data


@router.get("/config/host", summary="Settings kept in config.xml")
async def read_host_config(request: Request) -> dict[str, Any]:
    return _host_config(request)


@router.put("/config/host", summary="Save settings kept in config.xml")
async def update_host_config(
    session: Session, changes: Annotated[dict[str, Any], Body()], request: Request
) -> dict[str, Any]:
    clean = dict(changes)
    _check_access(clean, request)
    nivel_anterior = get_app_settings().log_level
    try:
        await save_host_settings(clean)
        if "log_level" in clean:
            await nivel_elevado.note_level_change(
                session, nivel_anterior, get_app_settings().log_level
            )
    except ValueError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    if "trusted_hosts" in clean:
        await acceso.report_trusted_hosts(session)
        await clear_message(session, acceso.MESSAGE_TRUSTED_HOSTS_DROPPED)
    await _retira_lo_guardado_del_aviso_de_acceso(session, set(clean))
    if "bind_address" in clean:
        await clear_message(session, MESSAGE_BIND_ADDRESS_FELL_BACK)
    await session.commit()
    configure_logging()
    log.info("config.xml updated: %s", ", ".join(sorted(clean)) or "none")
    return _host_config(request)


_ACCESS_MODES = frozenset(get_args(get_type_hints(AppSettings)["auth_method"]))


def _check_access(changes: dict[str, Any], request: Request) -> None:
    redes = changes.get("local_networks")
    settings = get_app_settings()
    metodo = changes.get("auth_method", settings.auth_method)
    if isinstance(metodo, str):
        metodo = metodo.strip().lower()
    if metodo not in _ACCESS_MODES:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"«{metodo}» is not an access mode. Use one of: {', '.join(sorted(_ACCESS_MODES))}.",
        )
    usuario = changes.get("auth_username", settings.auth_username)
    resumen = changes.get("auth_password_hash", settings.auth_password_hash)
    if metodo == "always" and (not (usuario and resumen)):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Asking for a password always needs a username and a password set. Set them first, or nobody will be able to sign in — including you.",
        )
    if (
        redes is not None
        and metodo == "except_local"
        and (not (usuario and resumen))
        and is_local(request)
        and (not is_local(request, network_list(redes)))
    ):
        quien = request.client.host if request.client else "this device"
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Your own address, {quien}, is not in these networks, and there is no password to sign in with. Add your network, or set a username and a password first — or nobody could sign in from here, including you.",
        )


_RAIZ_API = "/api/v1"


@router.get("/api-routes", summary="Every endpoint of this API, with what it does")
async def api_routes(request: Request) -> dict[str, Any]:
    routes = []
    for path, operations in request.app.openapi()["paths"].items():
        _, raiz, resto = path.partition(_RAIZ_API)
        if not raiz:
            continue
        for method, operation in operations.items():
            routes.append(
                {
                    "method": method.upper(),
                    "path": resto or "/",
                    "summary": operation.get("summary"),
                    "group": (operation.get("tags") or ["other"])[0],
                }
            )
    return {"base": _RAIZ_API, "total": len(routes), "routes": routes}


@router.get("/api-usage", summary="Usage of the APIs")
async def api_usage(
    session: Session,
    days: Annotated[int, Query(ge=1, le=MAX_DAYS)] = 1,
    api: Literal["lrclib", "v1"] = "lrclib",
) -> dict[str, Any]:
    since = (utcnow() - timedelta(days=days)).date()
    rows = list(
        await session.scalars(
            select(ApiUsage)
            .where(ApiUsage.day >= since, ApiUsage.api == api)
            .order_by(ApiUsage.day)
        )
    )
    totals = {
        "requests": 0,
        "served_local": 0,
        "forwarded": 0,
        "errors": 0,
        "rejected": 0,
    }
    for row in rows:
        totals["requests"] += row.requests
        totals["served_local"] += row.served_local
        totals["forwarded"] += row.forwarded
        totals["errors"] += row.errors
        totals["rejected"] += row.rejected
    ultima = max((row.updated_at for row in rows), default=None)
    served = totals["served_local"]
    requests = totals["requests"]
    return {
        "since": since.isoformat(),
        "totals": totals,
        "last_at": ultima,
        "served_local_pct": pct(served, requests),
        "endpoints": [
            {
                "day": row.day.isoformat(),
                "api": row.api,
                "endpoint": row.endpoint,
                "requests": row.requests,
                "served_local": row.served_local,
                "forwarded": row.forwarded,
                "errors": row.errors,
                "rejected": row.rejected,
                "last_at": row.updated_at,
            }
            for row in rows
        ],
    }


async def _raices_de_lidarr() -> list[dict[str, str | None]] | None:
    try:
        return [
            {"path": raiz.path, "source_path": raiz.source_path}
            for raiz in await root_folders()
        ]
    except SQLAlchemyError:
        log.error("About could not read the Lidarr root folders", exc_info=True)
        return None


@router.post(
    "/system/restart", summary="Restart Lydarr", status_code=status.HTTP_202_ACCEPTED
)
async def restart() -> dict[str, Any]:
    quien = reinicio.supervisor()
    if quien is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Nothing would start Lydarr again here. Restart it with what started it, for example by restarting its container.",
        )
    if not reinicio.restart_soon():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Lydarr is already restarting. Wait a moment and reload the page.",
        )
    return {"restarting": True, "supervisor": quien}


@router.get("/about", summary="Version, build and system details")
async def about(request: Request) -> dict[str, Any]:
    settings = get_settings()
    app_settings = get_app_settings()
    return {
        "version": __version__,
        "version_build": settings.version_build,
        "git_sha": settings.git_sha,
        "version_tag": settings.version_tag,
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()}",
        "timezone": settings.tz,
        "started_at": _STARTED_AT,
        "uptime_seconds": round(time.monotonic() - _STARTED_MONOTONIC),
        "restart": _restart_state(request),
        "paths": {
            "config": str(settings.config_dir),
            "database": str(settings.database_path),
            "logs": str(settings.logs_dir),
            "backups": str(settings.backups_path),
            "config_xml": str(host_config_path()),
            "recycle_bin": ", ".join((str(ruta) for ruta in recycle_roots())),
            "frontend": str(settings.frontend_dir),
        },
        "roots": {
            "lidarr": await _raices_de_lidarr(),
            "own": list(app_settings.own_root_folders),
        },
        "database": {
            "size_bytes": _file_size(settings.database_path),
            "schema_revision": await asyncio.to_thread(_schema_revision),
        },
        "tools": {
            "ffmpeg": await asyncio.to_thread(_tool_version, app_settings.ffmpeg_path),
            "ffprobe": await asyncio.to_thread(
                _tool_version, app_settings.ffprobe_path
            ),
        },
        "log_level": app_settings.log_level,
        "authentication": app_settings.auth_method,
        "access": {
            "your_address": request.client.host if request.client else None,
            "counts_as_local": is_local(request),
            "through_a_proxy": any(
                (
                    header in request.headers
                    for header in ("x-forwarded-for", "forwarded", "x-real-ip")
                )
            ),
            "your_networks": [
                _network_row(value) for value in app_settings.local_networks
            ],
        },
        "update": _update_info(),
    }


def _network_row(value: str) -> dict[str, Any]:
    try:
        red = parse_network(value)
    except NetworkError as error:
        return {"written": value, "resolved": None, "error": str(error)}
    return {
        "written": red.written,
        "resolved": red.resolved,
        "addresses": red.addresses,
        "wider_than_written": red.wider_than_written,
    }


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _schema_revision() -> str | None:
    try:
        with closing(sqlite3.connect(get_settings().database_path)) as connection:
            row = connection.execute(
                "SELECT version_num FROM alembic_version"
            ).fetchone()
    except sqlite3.Error:
        return None
    return row[0] if row else None


def _tool_version(executable: str) -> str | None:
    try:
        completed = subprocess.run(
            [executable, "-version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.splitlines()[0] if completed.stdout else None


def _update_info() -> dict[str, Any]:
    release = current_release()
    fallo = last_failure()
    falla = (
        {"failed_at": fallo.at.isoformat(), "failure": fallo.reason}
        if fallo is not None
        else {}
    )
    off = p7.TASK_UPDATE_CHECK in get_app_settings().disabled_tasks
    if release is None:
        return {"checked": False, "off": off, **falla}
    return {
        "checked": True,
        "off": off,
        "latest": release.version,
        "published_at": release.published_at,
        "url": release.url,
        "available": release.is_newer,
        **falla,
    }


def _progress(name: str) -> dict[str, Any] | None:
    progress = progress_for(name)
    if progress is None:
        return None
    return {
        "phase": progress.phase,
        "current": progress.current,
        "total": progress.total,
        "percent": progress.percent,
        "detail": progress.detail,
        "step": progress.step,
        "steps": progress.steps,
    }
