from __future__ import annotations
import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.core.registro import get_logger, mask_detail, mask_secrets
from app.core.settings_store import LOCK_TIMEOUT_MAX_HOURS, get_app_settings
from app.db.base import utcnow
from app.db.enums import ActionType, MessageLevel, RunStatus
from app.db.models import Task
from app.db.session import session_scope
from app.services.historial import record_action
from app.services.mensajes import clear_message, message_detail, raise_message

log = get_logger("Tasks")
_HEARTBEAT_MAX_LIFETIMES = 3
_HEARTBEAT_FALLBACK_SECONDS = 60.0
_HEARTBEAT_FLOOR = timedelta(seconds=10)
MESSAGE_TASK_INTERRUPTED = "task_interrupted"
MESSAGE_TASK_FAILED = "task_failed"
_REASON_LIMIT = 500
_INTERVAL_MARGIN = timedelta(minutes=1)
_LOCK_FLOOR = timedelta(minutes=2)
_PROCESS = uuid4().hex[:8]
_candados: ContextVar[dict[str, str]] = ContextVar("candados_de_la_corrida")


def inherited_locks() -> dict[str, str]:
    return _candados.get({})


class TaskBusy(Exception):
    pass


class ExpectedStop(Exception):
    pass


@dataclass
class TaskOutcome:
    status: RunStatus = RunStatus.COMPLETE
    message: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)
    crashed: bool = False

    def fail(self, message: str, status: RunStatus = RunStatus.FAILED) -> None:
        self.status = status
        self.message = message
        self.crashed = True

    def report(
        self, status: RunStatus, message: str | None = None, **detail: Any
    ) -> None:
        self.status = status
        self.message = message
        self.detail.update(detail)


@asynccontextmanager
async def task_run(
    name: str | Sequence[str], *, action: ActionType | None = None
) -> AsyncIterator[TaskOutcome]:
    nombres = (name,) if isinstance(name, str) else tuple(name)
    if not nombres:
        raise ValueError("task_run needs at least one task name")
    dueno = nombres[0]
    heredados = inherited_locks()
    owners: dict[str, str] = {}
    propios: list[str] = []
    plazo = max((_lock_lifetime(uno) for uno in nombres))
    vence = utcnow() + plazo
    try:
        for uno in sorted(set(nombres)):
            ya_mio = heredados.get(uno)
            owners[uno] = await _acquire(
                uno, marca_corrida=False, ya_es_mia=ya_mio, expires_at=vence
            )
            if ya_mio is None:
                propios.append(uno)
        esperado = await _mark_started(dueno)
    except BaseException:
        for uno in propios:
            await _release(uno, None, None, owners[uno])
        raise
    owner = owners[dueno]
    marca = _candados.set({**heredados, **owners})
    outcome = TaskOutcome()
    started = time.monotonic()
    log.debug("Task %s: started", _titulo(dueno))
    latido = (
        asyncio.create_task(
            _heartbeat(
                {uno: owners[uno] for uno in propios},
                lifetime=plazo,
                dueno=dueno,
                esperado=esperado,
            )
        )
        if propios
        else None
    )
    try:
        yield outcome
    except ExpectedStop as error:
        outcome.report(RunStatus.ABORTED, str(error))
        log.info(
            "Task %s: stopped after %.1f s - %s",
            _titulo(dueno),
            time.monotonic() - started,
            error,
        )
        raise
    except Exception as error:
        outcome.fail(str(error))
        log.error(
            "Task %s: failed after %.1f s - %s",
            _titulo(dueno),
            time.monotonic() - started,
            error,
            exc_info=True,
        )
        mark_logged(error)
        raise
    except BaseException:
        outcome.status = RunStatus.ABORTED
        outcome.message = "Interrupted before finishing."
        log.warning(
            "Task %s: interrupted after %.1f s",
            _titulo(dueno),
            time.monotonic() - started,
        )
        raise
    else:
        rutinaria = (
            outcome.status is RunStatus.COMPLETE
            and (not outcome.message)
            and _runs_often(dueno)
        )
        log.log(
            logging.DEBUG if rutinaria else logging.INFO,
            "Task %s: %s in %.1f s%s",
            _titulo(dueno),
            outcome.status.value,
            time.monotonic() - started,
            f" - {outcome.message}" if outcome.message else "",
        )
        if outcome.detail:
            log.debug("Task %s: %s", _titulo(dueno), outcome.detail)
    finally:
        if latido is not None:
            latido.cancel()
            try:
                await latido
            except asyncio.CancelledError:
                pass
            except BaseException:
                log.error(
                    "Task %s: the lock heartbeat died unexpectedly",
                    _titulo(dueno),
                    exc_info=True,
                )
        _candados.reset(marca)
        await _release(dueno, outcome, action, owner, soltar=dueno in propios)
        for uno in propios:
            if uno != dueno:
                await _release(uno, None, None, owners[uno])
        _warn_if_overrun(dueno, time.monotonic() - started)


async def _still_ours(name: str, owner: str) -> bool:
    async with session_scope() as session:
        task = await session.scalar(select(Task).where(Task.name == name))
    return task is not None and task.running and (task.lock_owner == owner)


async def _mark_started(name: str) -> timedelta | None:
    async with session_scope() as session:
        task = await get_or_create_task(session, name)
        anterior = _previous_duration(task)
        task.last_run_at = utcnow()
        task.last_status = RunStatus.RUNNING
    return anterior


def _previous_duration(task: Task) -> timedelta | None:
    if task.last_status is not RunStatus.COMPLETE:
        return None
    if task.last_run_at is None or task.last_finished_at is None:
        return None
    duracion = task.last_finished_at - task.last_run_at
    minima = timedelta(seconds=get_app_settings().task_slow_min_reference_s)
    return duracion if duracion >= minima else None


def lock_deadline(task: Task, *, lifetime: timedelta | None = None) -> datetime | None:
    if not task.running:
        return None
    if task.lock_expires_at is not None:
        return task.lock_expires_at
    if lifetime is not None and task.locked_at is not None:
        return task.locked_at + lifetime
    return None


def lock_is_live(
    task: Task, *, lifetime: timedelta | None = None, now: datetime | None = None
) -> bool:
    vence = lock_deadline(task, lifetime=lifetime)
    return vence is not None and vence > (now or utcnow())


def lock_is_live_clause() -> Any:
    return and_(Task.running.is_(True), Task.lock_expires_at > utcnow())


async def _acquire(
    name: str,
    *,
    marca_corrida: bool = True,
    ya_es_mia: str | None = None,
    expires_at: datetime | None = None,
) -> str:
    if ya_es_mia is not None and await _still_ours(name, ya_es_mia):
        if marca_corrida:
            await _mark_started(name)
        return ya_es_mia
    lifetime = _lock_lifetime(name)
    owner = f"{_PROCESS}:{uuid4().hex[:8]}"
    now = utcnow()
    async with session_scope() as session:
        task = await get_or_create_task(session, name)
        if task.running:
            expires = lock_deadline(task, lifetime=lifetime)
            if expires is not None and expires > now:
                raise TaskBusy(f"Task {name} is already running")
            log.warning(
                "Task %s: lock held by %s since %s expired at %s, taking it over (the previous run died halfway)",
                _titulo(name),
                task.lock_owner or "an unknown run",
                task.locked_at,
                expires,
            )
            await _note_interrupted(session, name)
        task.running = True
        task.locked_at = now
        task.lock_owner = owner
        task.lock_expires_at = expires_at or now + lifetime
        if marca_corrida:
            task.last_run_at = now
            task.last_status = RunStatus.RUNNING
    return owner


async def _heartbeat(
    owners: dict[str, str],
    *,
    lifetime: timedelta,
    dueno: str,
    esperado: timedelta | None = None,
) -> None:
    limite = utcnow() + lifetime * _HEARTBEAT_MAX_LIFETIMES
    arranco = utcnow()
    while True:
        try:
            espera = _heartbeat_interval(lifetime).total_seconds()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("Could not work out the heartbeat interval", exc_info=True)
            espera = _HEARTBEAT_FALLBACK_SECONDS
        try:
            await asyncio.sleep(espera)
        except asyncio.CancelledError:
            raise
        if utcnow() >= limite:
            log.warning(
                "The run holding %s has been going for more than %d lock lifetimes; the heartbeat stops so the lock can expire on its own",
                ", ".join(sorted(owners)),
                _HEARTBEAT_MAX_LIFETIMES,
            )
            return
        if not owners:
            return
        try:
            await _refresh_locks(owners, lifetime, limite=limite)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning(
                "Could not refresh the lock deadline of %s; the run continues",
                ", ".join(sorted(owners)),
                exc_info=True,
            )
        try:
            await _watch_duration(dueno, arranco, esperado or lifetime, medido=esperado)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning(
                "Could not check how long %s has been running; the run continues",
                dueno,
                exc_info=True,
            )


MESSAGE_TASK_SLOW = "task_running_long"
_YA_REGISTRADO = "_lydarr_logged"


def mark_logged(error: BaseException) -> None:
    with contextlib.suppress(AttributeError):
        setattr(error, _YA_REGISTRADO, True)


def already_logged(error: BaseException) -> bool:
    return bool(getattr(error, _YA_REGISTRADO, False))


def runs_on_its_own(name: str) -> bool:
    if name in get_app_settings().disabled_tasks:
        return False
    permitidas = get_settings().scheduled_task_names
    return not permitidas or name.lower() in permitidas


async def _watch_duration(
    dueno: str, arranco: datetime, referencia: timedelta, *, medido: timedelta | None
) -> None:
    llevamos = utcnow() - arranco
    if referencia <= timedelta(0):
        return
    ajustes = get_app_settings()
    veces = llevamos / referencia
    if veces < ajustes.task_slow_warn_factor:
        return
    grave = veces >= ajustes.task_slow_error_factor
    log.warning(
        "Task %s has been running for %s, %.1fx its %s of %s",
        _titulo(dueno),
        _corto(llevamos),
        veces,
        "usual duration" if medido is not None else "lock lifetime",
        _corto(referencia),
    )
    if medido is None:
        return
    async with session_scope() as session:
        await raise_message(
            session,
            f"{MESSAGE_TASK_SLOW}:task:{dueno}",
            level=MessageLevel.ERROR if grave else MessageLevel.WARNING,
            detail={
                "task": dueno,
                "running_for": _corto(llevamos),
                "usual": _corto(referencia),
                "times": round(veces, 1),
            },
            detection=False,
        )


def _corto(cuanto: timedelta) -> str:
    total = int(cuanto.total_seconds())
    horas, resto = divmod(total, 3600)
    minutos, segundos = divmod(resto, 60)
    if horas:
        return f"{horas}h {minutos:02d}m"
    if minutos:
        return f"{minutos}m {segundos:02d}s"
    return f"{segundos}s"


def _heartbeat_interval(lifetime: timedelta) -> timedelta:
    configurado = timedelta(seconds=get_app_settings().lock_heartbeat_seconds)
    return max(_HEARTBEAT_FLOOR, min(configurado, lifetime / 3))


async def _refresh_locks(
    owners: dict[str, str], lifetime: timedelta, *, limite: datetime | None = None
) -> None:
    vence = utcnow() + lifetime
    if limite is not None:
        vence = min(vence, limite)
    refrescados: list[str] = []
    perdidos: list[str] = []
    async with session_scope() as session:
        for nombre, owner in owners.items():
            task = await session.scalar(select(Task).where(Task.name == nombre))
            if task is None or not task.running or task.lock_owner != owner:
                perdidos.append(nombre)
                continue
            task.lock_expires_at = vence
            refrescados.append(nombre)
    for nombre in perdidos:
        owners.pop(nombre, None)
    if perdidos:
        log.warning(
            "The lock of %s no longer belongs to this run: another run took it while this one was still working. Two runs are on the same data",
            ", ".join(sorted(perdidos)),
        )
    if refrescados:
        log.debug("Lock deadline refreshed for %s", ", ".join(sorted(refrescados)))


async def release_orphan_locks() -> int:
    async with session_scope() as session:
        held = list(await session.scalars(select(Task).where(Task.running.is_(True))))
        if not held:
            return 0
        for task in held:
            log.warning(
                "Task %s: lock still held by %s from a previous run, releasing it",
                _titulo(task.name),
                task.lock_owner or "an unknown run",
            )
            task.running = False
            task.locked_at = None
            task.lock_owner = None
            task.lock_expires_at = None
        await _note_interrupted(session, *(task.name for task in held))
    return len(held)


async def _note_interrupted(session: AsyncSession, *names: str) -> None:
    previous = await message_detail(session, MESSAGE_TASK_INTERRUPTED) or {}
    tasks = sorted({*_listed(previous), *names})
    await raise_message(
        session,
        MESSAGE_TASK_INTERRUPTED,
        level=MessageLevel.WARNING,
        detail={
            "detail": "A task was cut short and its run was lost. Its lock outlived the run that took it, which usually means Lydarr was restarted or the process died halfway. Nothing is broken: the task runs again on its next turn, and you can also start it by hand.",
            **_tareas_del_aviso(tasks),
        },
    )


def _listed(detail: dict[str, Any]) -> list[str]:
    crudo = detail.get("task_keys", detail.get("tasks", ""))
    return [item for item in str(crudo).split(", ") if item]


def _tareas_del_aviso(tasks: Sequence[str]) -> dict[str, str]:
    return {
        "task_keys": ", ".join(tasks),
        "tasks": ", ".join((_como_se_ve(name)[0] for name in tasks)),
    }


def _trimmed(reason: str | None) -> str:
    if not reason:
        return "no reason was given"
    if len(reason) <= _REASON_LIMIT:
        return reason
    return f"{reason[:_REASON_LIMIT]}… (truncated; the technical log has it whole)"


async def _note_failure(session: AsyncSession, name: str, reason: str | None) -> None:
    previous = await message_detail(session, MESSAGE_TASK_FAILED) or {}
    tasks = sorted({*_listed(previous), name})
    await raise_message(
        session,
        MESSAGE_TASK_FAILED,
        level=MessageLevel.ERROR,
        detail={"detail": _frase_de_fallo(name, reason), **_tareas_del_aviso(tasks)},
    )


def _frase_de_fallo(name: str, reason: str | None) -> str:
    titulo, siguiente = (_como_se_ve(name)[0], _que_sigue(name))
    motivo = _trimmed(reason).rstrip(" .")
    return f"The {titulo} task did not finish: {motivo}. {siguiente} The technical log has the full trace."


def _que_sigue(name: str) -> str:
    from app.core.planificador import build_schedule
    from app.processes.p7_mantenimiento import SUBTASKS

    if name in SUBTASKS:
        return f"It runs again with {_como_se_ve(SUBTASKS[name][0])[0]}."
    tarea = next((item for item in build_schedule() if item.name == name), None)
    if tarea is None or tarea.manual_only:
        return "Start it again by hand when you want."
    if tarea.internal:
        return "It runs again on its own."
    if tarea.waiting_for is not None:
        return "It runs on its own once Lydarr has what it waits for, in Settings."
    if not tarea.runs_on_its_own:
        return "It does not run on its own right now, so start it by hand."
    return "It runs again on its next turn, and you can also start it by hand."


def _titulo(name: str) -> str:
    try:
        return _como_se_ve(name)[0]
    except Exception:
        return name


def _como_se_ve(name: str) -> tuple[str, bool]:
    from app.core.planificador import MANUAL_DESCRIPTIONS, build_schedule

    tarea = next((item for item in build_schedule() if item.name == name), None)
    if tarea is None:
        return (MANUAL_DESCRIPTIONS.get(name, name), False)
    return (tarea.description, tarea.internal)


async def _clear_failure(session: AsyncSession, name: str) -> None:
    previous = await message_detail(session, MESSAGE_TASK_FAILED)
    if previous is None:
        return
    tasks = _listed(previous)
    if name not in tasks:
        return
    tasks.remove(name)
    if not tasks:
        await clear_message(session, MESSAGE_TASK_FAILED)
        return
    sigue = tasks[0]
    motivo = await session.scalar(select(Task.last_message).where(Task.name == sigue))
    await raise_message(
        session,
        MESSAGE_TASK_FAILED,
        level=MessageLevel.ERROR,
        detail={
            **previous,
            "detail": _frase_de_fallo(sigue, motivo),
            **_tareas_del_aviso(tasks),
        },
        detection=False,
    )


CHATTY_INTERVAL = timedelta(minutes=5)


def _runs_often(name: str) -> bool:
    interval = _interval_of(name)
    return interval is not None and interval <= CHATTY_INTERVAL


def _warn_if_overrun(name: str, elapsed: float) -> None:
    interval = _interval_of(name)
    if interval is None or elapsed <= interval.total_seconds():
        return
    log.warning(
        "Task %s: took %.1f s, longer than its own %s window. Runs will pile up and be skipped; give it more room or find out what is slowing it down",
        _titulo(name),
        elapsed,
        interval,
    )


def _lifetime_ceiling() -> timedelta:
    horas = min(LOCK_TIMEOUT_MAX_HOURS, get_app_settings().task_lock_timeout_hours)
    return max(_LOCK_FLOOR, timedelta(hours=horas))


def max_pass_lifetime() -> timedelta:
    return _lifetime_ceiling() * _HEARTBEAT_MAX_LIFETIMES


def _lock_lifetime(name: str) -> timedelta:
    ceiling = _lifetime_ceiling()
    interval = _interval_of(name)
    if interval is None:
        return ceiling
    return min(ceiling, max(_LOCK_FLOOR, interval - _INTERVAL_MARGIN))


def task_cadence(name: str) -> timedelta | None:
    return _interval_of(name)


def _interval_of(name: str) -> timedelta | None:
    from app.core.planificador import build_schedule

    scheduled = next((item for item in build_schedule() if item.name == name), None)
    if scheduled is None:
        return None
    if scheduled.interval_seconds:
        return timedelta(seconds=scheduled.interval_seconds)
    if scheduled.cron:
        return _cron_interval(scheduled.cron)
    return None


def _cron_interval(
    expression: str, *, since: datetime | None = None
) -> timedelta | None:
    try:
        trigger = CronTrigger.from_crontab(expression, timezone=get_settings().tz)
    except (ValueError, KeyError):
        return None
    first = trigger.get_next_fire_time(None, since or datetime.now(trigger.timezone))
    if first is None:
        return None
    following = trigger.get_next_fire_time(None, first + timedelta(seconds=1))
    if following is None:
        return None
    interval = following.astimezone(UTC) - first.astimezone(UTC)
    return interval if interval > timedelta(0) else None


async def _release(
    name: str,
    outcome: TaskOutcome | None,
    action: ActionType | None,
    owner: str,
    *,
    soltar: bool = True,
) -> None:
    async with session_scope() as session:
        task = await get_or_create_task(session, name)
        if task.lock_owner != owner:
            log.error(
                "Task %s: its lock now belongs to %s and not to this run (%s), so it stays put and this outcome is not written. Two runs overlapped: the lock was taken over while this one was still working",
                _titulo(name),
                task.lock_owner,
                owner,
            )
            clear_progress(name)
            return
        clear_progress(name)
        if soltar:
            task.running = False
            task.locked_at = None
            task.lock_owner = None
            task.lock_expires_at = None
        if outcome is None:
            return
        task.last_finished_at = utcnow()
        task.last_status = outcome.status
        await clear_message(session, f"{MESSAGE_TASK_SLOW}:task:{name}")
        task.last_message = (
            mask_secrets(outcome.message) if outcome.message else outcome.message
        )
        if outcome.detail:
            task.last_detail = mask_detail(outcome.detail)
        if action is not None:
            await record_action(
                session,
                action,
                detail={
                    "task": name,
                    "status": outcome.status.value,
                    "message": outcome.message,
                    **outcome.detail,
                },
            )
    await _record_constancia(name, outcome, avisa=soltar)


async def _record_constancia(
    name: str, outcome: TaskOutcome, *, avisa: bool = True
) -> None:
    try:
        async with session_scope() as session:
            if outcome.crashed:
                await record_action(
                    session,
                    ActionType.TASK_FAILED,
                    detail={"task": name, "message": outcome.message},
                )
                if avisa:
                    await _note_failure(session, name, outcome.message)
            elif outcome.status in (RunStatus.COMPLETE, RunStatus.INCOMPLETE):
                await _clear_failure(session, name)
    except Exception:
        log.error(
            "Task %s: its outcome could not be recorded in the history or the messages. The lock is already released and the technical log keeps the original failure",
            _titulo(name),
            exc_info=True,
        )


async def get_or_create_task(session: AsyncSession, name: str) -> Task:
    task = await session.scalar(select(Task).where(Task.name == name))
    if task is None:
        task = Task(name=name)
        session.add(task)
        await session.flush()
    return task


@dataclass
class Progress:
    phase: str = ""
    current: int = 0
    total: int | None = None
    detail: str = ""
    step: int = 0
    steps: int = 0
    updated_at: float = field(default_factory=time.monotonic)

    @property
    def percent(self) -> float | None:
        if not self.total:
            return None
        return min(100.0, 100.0 * self.current / self.total)


_progress: dict[str, Progress] = {}


def report_progress(
    name: str,
    *,
    phase: str = "",
    current: int = 0,
    total: int | None = None,
    detail: str = "",
    step: int | None = None,
    steps: int | None = None,
) -> None:
    anterior = _progress.get(name)
    _progress[name] = Progress(
        phase=phase,
        current=current,
        total=total,
        detail=detail,
        step=step if step is not None else anterior.step if anterior else 0,
        steps=steps if steps is not None else anterior.steps if anterior else 0,
    )


def progress_for(name: str) -> Progress | None:
    return _progress.get(name)


def clear_progress(name: str) -> None:
    _progress.pop(name, None)


def request_lyric_import(huerfanas: int) -> None:
    if huerfanas <= 0:
        return
    from app.core.planificador import get_scheduler
    from app.processes import p7_mantenimiento as p7

    get_scheduler().pedir_turno(
        p7.TASK_STATE_RECONCILE,
        motivo=f"{huerfanas} lyric file(s) on disk that Lydarr does not know yet",
    )


def request_coverage_snapshot(motivo: str) -> None:
    from app.core.planificador import get_scheduler
    from app.processes import p7_mantenimiento as p7

    get_scheduler().pedir_turno(p7.TASK_COVERAGE, motivo=motivo)
