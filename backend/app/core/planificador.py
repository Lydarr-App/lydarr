from __future__ import annotations
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from app.core.config import get_settings
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.db.enums import MessageLevel
from app.db.session import session_scope
from app.processes import p1_sincronizacion, p2_escaneo, p3_reconciliacion, p6_escritura
from app.processes import p7_mantenimiento as p7
from app.services import avisos_plex, nivel_elevado, primera_partida
from app.services.mensajes import raise_message
from app.services.tareas import (
    TaskBusy,
    already_logged,
    inherited_locks,
    runs_on_its_own,
)

log = get_logger("Scheduler")
MANUAL_DESCRIPTIONS = {
    "refresh": "Targeted refresh: catalogue, disk and state",
    "resolve_lyrics": "Lyrics lookup",
    "validate_lrc": "Validate .lrc files",
    "orphan_lyrics": "Recycle orphans",
    "clean_recycle": "Empty recycle bin",
    "clean_artwork": "Clean artwork cache",
    "purge_old_records": "Purge history",
    "scan_collection": "Rescan my own collection",
}
MANUAL_SUMMARIES = {
    "refresh": "The pass behind the refresh button of an artist or an album: asks Lidarr, scans that folder and reconciles it, in one go.",
    "resolve_lyrics": "Looks up lyrics on LRCLIB for the files you picked. This is the pass the search buttons of the library run.",
}
MESSAGE_TASK_STARVED = "task_never_ran"
_NAME_SHOWN = 64
_NAMES_MAX = 10


@dataclass(frozen=True, slots=True)
class ScheduledTask:
    name: str
    run: Callable[[], Awaitable[Any]]
    interval_seconds: int | None = None
    cron: str | None = None
    description: str = ""
    summary: str = ""
    manual_only: bool = False
    internal: bool = False
    process: str = ""
    setting_key: str | None = None
    needs: str | None = None
    requires_choice: bool = False
    after_start: bool = False

    @property
    def enabled(self) -> bool:
        return self.name not in get_app_settings().disabled_tasks

    @property
    def allowed_by_environment(self) -> bool:
        if self.manual_only:
            return True
        permitidas = get_settings().scheduled_task_names
        return not permitidas or self.name.lower() in permitidas

    @property
    def runs_on_its_own(self) -> bool:
        return (
            self.enabled
            and self.allowed_by_environment
            and (self.waiting_for is None)
            and (not self.undecided)
        )

    @property
    def waiting_for(self) -> str | None:
        return primera_partida.waiting_for(self.needs)

    @property
    def undecided(self) -> bool:
        return self.requires_choice and (not get_app_settings().find_lyrics_decided)


def internal_task_names() -> frozenset[str]:
    return frozenset((task.name for task in build_schedule() if task.internal))


def internal_schedule_keys() -> frozenset[str]:
    return frozenset(
        (
            task.setting_key
            for task in build_schedule()
            if task.internal and task.setting_key and (task.cron is not None)
        )
    )


def build_schedule() -> list[ScheduledTask]:
    settings = get_app_settings()
    return [
        ScheduledTask(
            name=p1_sincronizacion.TASK_NAME,
            needs=primera_partida.NEEDS_LIDARR,
            process="P1",
            run=p1_sincronizacion.sync_catalog,
            interval_seconds=settings.lidarr_sync_interval_s,
            setting_key="lidarr_sync_interval_s",
            description="Sync with Lidarr",
            summary="Brings Lidarr's catalogue into Lydarr: artists, albums, tracks and the path of every file Lidarr has.",
        ),
        ScheduledTask(
            name=p2_escaneo.TASK_NAME,
            needs=primera_partida.NEEDS_MUSIC,
            process="P2",
            run=p2_escaneo.scan_library,
            cron=settings.scan_cron,
            setting_key="scan_cron",
            description="Scan folders",
            summary="Walks your music folders, identifies every audio file by its audio stream and reads its tags.",
        ),
        ScheduledTask(
            name=p3_reconciliacion.TASK_NAME,
            needs=primera_partida.NEEDS_MUSIC,
            process="P3",
            run=p3_reconciliacion.reconcile,
            cron=settings.reconcile_cron,
            setting_key="reconcile_cron",
            description="Reconciliation",
            summary="Matches the files on disk against Lidarr's catalogue and gives each one its state.",
        ),
        ScheduledTask(
            name=p7.TASK_DECATALOGED,
            needs=primera_partida.NEEDS_LIDARR,
            process="P7",
            run=p7.handle_decataloged,
            cron=settings.decataloged_cron,
            setting_key="decataloged_cron",
            description="Find decatalogued",
            summary="Finds artists and albums Lidarr no longer has, and marks their files instead of losing them.",
        ),
        ScheduledTask(
            name=p7.TASK_STATE_RECONCILE,
            needs=primera_partida.NEEDS_MUSIC,
            process="P7",
            run=p7.reconcile_state,
            cron=settings.state_reconcile_cron,
            setting_key="state_reconcile_cron",
            description="Check and import lyric files",
            summary="Checks that every lyric the database claims to have is really on disk, and the other way round, and imports the lyric files Lydarr does not know yet.",
        ),
        ScheduledTask(
            name=p6_escritura.TASK_NAME,
            needs=primera_partida.NEEDS_MUSIC,
            process="P6",
            internal=True,
            run=p6_escritura.write_pending,
            cron=settings.write_lyrics_cron,
            setting_key="write_lyrics_cron",
            description="Write pending lyric files",
            summary="Writes the lyric files —synced to .lrc, plain to .txt— for lyrics that are already resolved but not yet on disk.",
        ),
        ScheduledTask(
            name=p7.TASK_COVERAGE,
            process="P7",
            internal=True,
            run=p7.capture_coverage,
            cron=settings.coverage_capture_cron,
            setting_key="coverage_capture_cron",
            description="Coverage snapshot",
            summary="Takes the daily snapshot the Coverage charts are drawn from.",
        ),
        ScheduledTask(
            name=p7.TASK_CLEANUP,
            process="P7",
            run=p7.cleanup,
            cron=settings.cleanup_cron,
            setting_key="cleanup_cron",
            description="Clean up",
            summary="Empties the recycle bin, drops cover images no album uses and purges history past its retention. Each one keeps its own retention setting.",
        ),
        ScheduledTask(
            name=p6_escritura.TASK_EMBEDDED,
            needs=primera_partida.NEEDS_MUSIC,
            process="P6",
            run=p6_escritura.apply_embedded_lyrics,
            cron=settings.embedded_lyrics_cron,
            setting_key="embedded_lyrics_cron",
            description="Embedded lyrics",
            summary="Applies the Embedded lyrics setting to the lyric inside your audio files: removes it, or puts Lydarr's there, and always cleans junk. Only files that changed since the last run are opened.",
        ),
        ScheduledTask(
            name=avisos_plex.TASK_NAME,
            process="P6",
            run=avisos_plex.notify_plex,
            cron=settings.plex_notify_cron,
            setting_key="plex_notify_cron",
            description="Notify Plex",
            summary="Asks Plex to reread the albums whose lyric files changed, so their lyrics show up without waiting for its next library scan.",
        ),
        ScheduledTask(
            name=p7.TASK_RETRY_LYRICS,
            needs=primera_partida.NEEDS_MUSIC,
            requires_choice=True,
            process="P4+P6",
            run=p7.retry_lyrics,
            cron=settings.lyrics_retry_cron,
            setting_key="lyrics_retry_cron",
            description="Find lyrics",
            summary="Looks up the lyrics that are still missing and writes what it finds.",
        ),
        ScheduledTask(
            name=p7.TASK_BACKUP,
            process="P7",
            run=p7.backup_database,
            cron=settings.backup_cron,
            setting_key="backup_cron",
            description="Database backup",
            summary="Copies the database to the backups folder and removes the ones past retention.",
        ),
        ScheduledTask(
            name=p7.TASK_UPDATE_CHECK,
            process="P7",
            run=p7.check_updates,
            cron=settings.update_check_cron,
            setting_key="update_check_cron",
            description="Check for updates",
            summary="Checks whether a newer Lydarr release is available.",
            after_start=True,
        ),
        ScheduledTask(
            name=p7.TASK_REFRESH_METADATA,
            needs=primera_partida.NEEDS_LIDARR,
            process="P7",
            run=p7.refresh_metadata,
            manual_only=True,
            description="Refresh file details",
            summary="Re-reads every file for details Lydarr did not use to store. Only needed after an upgrade that starts keeping something new.",
        ),
        ScheduledTask(
            name=p7.TASK_LIDARR_HEALTH,
            process="P7",
            internal=True,
            run=p7.check_lidarr,
            interval_seconds=settings.lidarr_probe_interval_s,
            setting_key="lidarr_probe_interval_s",
            description="Lidarr heartbeat",
            summary="Asks Lidarr whether it is responding. Feeds the connection indicator in the header and the sidebar.",
        ),
        ScheduledTask(
            name=p7.TASK_LOG_LEVEL,
            process="P7",
            internal=True,
            run=p7.enforce_log_level,
            interval_seconds=int(nivel_elevado.CHECK_INTERVAL.total_seconds()),
            description="Restore log level",
            summary="Puts the log level back to normal when a raised one reaches its deadline.",
        ),
    ]


_TRAS_ARRANCAR = ":after_start"


class Scheduler:
    def __init__(self) -> None:
        self._scheduler = AsyncIOScheduler(timezone=get_settings().tz)
        self._pedidos: set[asyncio.Task[None]] = set()
        self._tras_arrancar: datetime | None = None

    def start(self) -> None:
        self._tras_arrancar = _now() + timedelta(
            seconds=get_app_settings().startup_task_delay_s
        )
        self.reload()
        self._scheduler.start()

    def reload(self) -> None:
        self._scheduler.remove_all_jobs()
        fuera: list[str] = []
        for task in build_schedule():
            if not task.allowed_by_environment:
                fuera.append(task.name)
                continue
            if not task.enabled:
                log.info("Task %s is disabled and will not run on its own", task.name)
                continue
            trigger = _trigger(task)
            if trigger is None:
                continue
            self._scheduler.add_job(
                _guarded(task, trigger),
                trigger=trigger,
                id=task.name,
                name=task.description or task.name,
                coalesce=True,
                max_instances=1,
                misfire_grace_time=None,
            )
        programadas = len(self._scheduler.get_jobs())
        self._programar_tras_arrancar()
        _report_environment_limit(fuera, programadas=programadas)

    def _programar_tras_arrancar(self) -> None:
        cuando = self._tras_arrancar
        if cuando is None or cuando <= _now():
            return
        if not primera_partida.first_pass_done():
            return
        for task in build_schedule():
            trigger = _trigger(task)
            if (
                not task.after_start
                or trigger is None
                or self._scheduler.get_job(task.name) is None
            ):
                continue
            self._scheduler.add_job(
                _guarded(task, trigger),
                trigger=DateTrigger(run_date=cuando),
                id=f"{task.name}{_TRAS_ARRANCAR}",
                name=task.description or task.name,
                max_instances=1,
                misfire_grace_time=None,
            )

    def pedir_turno(self, nombre: str, *, motivo: str) -> bool:
        if inherited_locks():
            log.debug(
                "Not asking for %s: a pass is already holding locks, and it will reconcile on its own",
                nombre,
            )
            return False
        etiqueta = f"turno:{nombre}"
        if any(
            (
                not pedido.done() and pedido.get_name() == etiqueta
                for pedido in self._pedidos
            )
        ):
            log.debug("A turn for %s was already requested; not asking twice", nombre)
            return False
        tarea = next((item for item in build_schedule() if item.name == nombre), None)
        if tarea is None:
            log.error("Cannot ask for %s to run: there is no such task", nombre)
            return False
        if not runs_on_its_own(nombre):
            log.info(
                "Not asking for %s to run: it does not run on its own right now", nombre
            )
            return False
        log.info("Asking %s to run soon: %s", nombre, motivo)
        trigger = _trigger(tarea)
        pedido = asyncio.create_task(
            _insistir(tarea, limite=_next_fire_time(trigger) if trigger else None),
            name=etiqueta,
        )
        self._pedidos.add(pedido)
        pedido.add_done_callback(self._pedidos.discard)
        return True

    async def shutdown(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
        await self.end_requests()

    async def end_requests(self) -> None:
        for pedido in list(self._pedidos):
            pedido.cancel()
        if self._pedidos:
            await asyncio.gather(*self._pedidos, return_exceptions=True)

    @property
    def jobs(self) -> list[Any]:
        return [
            job
            for job in self._scheduler.get_jobs()
            if not job.id.endswith(_TRAS_ARRANCAR)
        ]

    def next_run_at(self, name: str) -> datetime | None:
        veces = [
            vez
            for job in (
                self._scheduler.get_job(name),
                self._scheduler.get_job(f"{name}{_TRAS_ARRANCAR}"),
            )
            if (vez := getattr(job, "next_run_time", None)) is not None
        ]
        return min(veces, default=None)

    def next_run_from(self, name: str, earliest: datetime | None) -> datetime | None:
        proxima = self.next_run_at(name)
        if proxima is None or earliest is None:
            return proxima
        desde = earliest.replace(tzinfo=UTC)
        if proxima >= desde:
            return proxima
        job = self._scheduler.get_job(name)
        if job is None:
            return None
        return job.trigger.get_next_fire_time(None, desde.astimezone(proxima.tzinfo))


def _report_environment_limit(fuera: list[str], *, programadas: int) -> None:
    permitidas = get_settings().scheduled_task_names
    if not permitidas:
        return
    conocidas = {task.name.lower() for task in build_schedule()}
    desconocidas = sorted(permitidas - conocidas)
    if desconocidas:
        log.warning(
            "SCHEDULER_TASKS names %d task(s) that do not exist: %s. Check the spelling: a name that matches nothing simply does not run",
            len(desconocidas),
            ", ".join(
                (repr(nombre[:_NAME_SHOWN]) for nombre in desconocidas[:_NAMES_MAX])
            ),
        )
    if not fuera:
        log.warning(
            "SCHEDULER_TASKS is set and leaves nothing out: %d task(s) scheduled",
            programadas,
        )
        return
    log.warning(
        "SCHEDULER_TASKS is set: %d task(s) actually scheduled, %d left out by the environment: %s",
        programadas,
        len(fuera),
        ", ".join(sorted(fuera)),
    )


def _now() -> datetime:
    return datetime.now(ZoneInfo(get_settings().tz))


def _next_fire_time(trigger: CronTrigger | IntervalTrigger) -> datetime | None:
    return trigger.get_next_fire_time(None, _now())


async def _report_starvation(task: ScheduledTask) -> None:
    async with session_scope() as session:
        await raise_message(
            session,
            MESSAGE_TASK_STARVED,
            level=MessageLevel.WARNING,
            detail={"task": task.name, "description": task.description},
        )


def _trigger(
    task: ScheduledTask, ahora: datetime | None = None
) -> CronTrigger | IntervalTrigger | None:
    timezone = get_settings().tz
    if task.cron:
        return CronTrigger.from_crontab(task.cron, timezone=timezone)
    if task.interval_seconds:
        ahora = ahora or _now()
        medianoche = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
        return IntervalTrigger(
            seconds=task.interval_seconds, start_date=medianoche, timezone=timezone
        )
    return None


def _guarded(
    task: ScheduledTask, trigger: CronTrigger | IntervalTrigger
) -> Callable[[], Awaitable[None]]:

    async def run() -> None:
        await _insistir(task, limite=_next_fire_time(trigger))

    return run


async def _insistir(task: ScheduledTask, *, limite: datetime | None) -> None:
    while True:
        if task.waiting_for is not None:
            log.debug(
                "Task %s waits for %s; not running it", task.name, task.waiting_for
            )
            return
        if task.undecided:
            log.debug("Task %s waits for the user to choose; not running it", task.name)
            return
        if not task.runs_on_its_own:
            log.info(
                "Task %s was switched off while waiting for its turn; not running it",
                task.name,
            )
            return
        try:
            await task.run()
            return
        except TaskBusy:
            pass
        except Exception as error:
            log.error(
                "Task %s did not finish: %s",
                task.name,
                error,
                exc_info=not already_logged(error),
            )
            return
        espera = get_app_settings().task_retry_delay_s
        ahora = _now()
        if limite is None or ahora + timedelta(seconds=espera) >= limite:
            log.warning(
                "Task %s never ran: its lock stayed busy until the next scheduled run",
                task.name,
            )
            await _report_starvation(task)
            return
        log.info(
            "Task %s is busy; retrying in %.0f s (window ends %s)",
            task.name,
            espera,
            limite.isoformat(timespec="seconds"),
        )
        await asyncio.sleep(espera)


_scheduler: Scheduler | None = None


def get_scheduler() -> Scheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = Scheduler()
    return _scheduler
