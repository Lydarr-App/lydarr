from __future__ import annotations
from enum import StrEnum


class FileStatus(StrEnum):
    PRESENT = "present"
    READ_ERROR = "read_error"
    MISSING = "missing"
    REPLACED = "replaced"
    MOVED = "moved"


ON_DISK = (FileStatus.PRESENT, FileStatus.READ_ERROR)


class CatalogStatus(StrEnum):
    CATALOGED = "cataloged"
    UNCATALOGED = "uncataloged"


class QualityChangeKind(StrEnum):
    SAME_PATH = "same_path"
    REPLACED = "replaced"


class TrackStatus(StrEnum):
    WITH_FILE = "with_file"
    PENDING = "pending"
    INCONSISTENT = "inconsistent"


class LyricsStatus(StrEnum):
    SYNCED = "synced"
    PLAIN = "plain"
    INSTRUMENTAL = "instrumental"
    POSSIBLE_INSTRUMENTAL = "possible_instrumental"
    INSTRUMENTAL_CONFIRMED = "instrumental_confirmed"
    NOT_FOUND = "not_found"
    REVIEW = "review"
    MEDLEY = "medley"
    RESOLVED_VIA_WORK = "resolved_via_work"
    NO_WORK = "no_work"
    WORK_WITHOUT_LYRICS = "work_without_lyrics"
    WORK_AMBIGUOUS = "work_ambiguous"
    NOT_A_COVER = "not_a_cover"


COVERED_LYRICS_STATUSES: frozenset[LyricsStatus] = frozenset(
    {
        LyricsStatus.SYNCED,
        LyricsStatus.PLAIN,
        LyricsStatus.RESOLVED_VIA_WORK,
        LyricsStatus.INSTRUMENTAL,
        LyricsStatus.INSTRUMENTAL_CONFIRMED,
    }
)
NEEDS_REVIEW_STATUSES: frozenset[LyricsStatus] = frozenset(
    {
        LyricsStatus.REVIEW,
        LyricsStatus.POSSIBLE_INSTRUMENTAL,
        LyricsStatus.MEDLEY,
        LyricsStatus.WORK_AMBIGUOUS,
        LyricsStatus.NO_WORK,
    }
)


def needs_decision(
    status: LyricsStatus | None,
    doubt: VersionDoubt | None,
    offer: bool = False,
    provenance: bool = False,
) -> bool:
    return status in NEEDS_REVIEW_STATUSES or doubt is not None or offer or provenance


def coverage_bucket(status: LyricsStatus | None) -> str:
    match status:
        case LyricsStatus.SYNCED | LyricsStatus.RESOLVED_VIA_WORK:
            return "synced"
        case LyricsStatus.PLAIN:
            return "plain"
        case LyricsStatus.INSTRUMENTAL | LyricsStatus.INSTRUMENTAL_CONFIRMED:
            return "instrumental"
        case _:
            return "none"


INSTRUMENTAL_STATUSES: frozenset[LyricsStatus] = frozenset(
    (estado for estado in LyricsStatus if coverage_bucket(estado) == "instrumental")
)
NO_LYRIC_AFTER_LOOKUP = (LyricsStatus.NOT_FOUND, LyricsStatus.POSSIBLE_INSTRUMENTAL)
NO_LYDARR_LYRIC = (*NO_LYRIC_AFTER_LOOKUP, LyricsStatus.INSTRUMENTAL)


def is_writable(source: LyricsSource | None, status: LyricsStatus | None) -> bool:
    return source is not None or status in INSTRUMENTAL_STATUSES


def expects_lrc_file(status: LyricsStatus | None) -> bool:
    return coverage_bucket(status) in ("synced", "plain")


def unresolved_kind(status: LyricsStatus | None) -> str | None:
    if status is None:
        return "unsearched"
    if coverage_bucket(status) in {"synced", "plain"}:
        return None
    if coverage_bucket(status) == "instrumental":
        return "instrumental"
    return "retrying" if status in RETRYABLE_LYRICS_STATUSES else "settled"


RETRYABLE_LYRICS_STATUSES: frozenset[LyricsStatus] = frozenset(
    {
        LyricsStatus.NOT_FOUND,
        LyricsStatus.POSSIBLE_INSTRUMENTAL,
        LyricsStatus.WORK_WITHOUT_LYRICS,
    }
)


class VersionDoubt(StrEnum):
    OTHER_VERSION = "other_version"
    ENDS_EARLY = "ends_early"


class DiscardReason(StrEnum):
    REPLACED = "replaced"
    FORMAT_CHANGED = "format_changed"
    INSTRUMENTAL = "instrumental"
    REMOVED = "removed"
    ORPHAN = "orphan"
    LOOSE = "loose"
    DELETED = "deleted"
    HYGIENE = "hygiene"
    REVIEW = "review"
    FOREIGN_TXT = "foreign_txt"


class AliasSource(StrEnum):
    MANUAL = "manual"
    MUSICBRAINZ = "musicbrainz"


class LyricsSource(StrEnum):
    LRCLIB = "lrclib"
    MANUAL = "manual"
    MANUAL_EXTERNAL = "manual_external"
    IMPORT = "import"


HUMAN_SOURCES: frozenset[LyricsSource] = frozenset(
    {LyricsSource.MANUAL, LyricsSource.MANUAL_EXTERNAL}
)


class RunStatus(StrEnum):
    RUNNING = "running"
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    ABORTED = "aborted"
    FAILED = "failed"


class WebhookMode(StrEnum):
    NORMAL = "normal"
    AVALANCHE = "avalanche"


class WebhookOutcome(StrEnum):
    SYNCED = "synced"
    ROOT_NOT_RESOLVED = "root_not_resolved"
    LIDARR_DOWN = "lidarr_down"
    COVERED = "covered"
    DEFERRED = "deferred"
    FAILED = "failed"


class MessageLevel(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class WriteAudioTags(StrEnum):
    NO = "no"
    NEW_FILES = "newFiles"
    ALL_FILES = "allFiles"
    SYNC = "sync"


class EntityType(StrEnum):
    ARTIST = "artist"
    ALBUM = "album"
    MESSAGE = "message"
    TRACK = "track"
    FILE = "file"
    LYRICS = "lyrics"
    ROOT_FOLDER = "root_folder"


class ActionType(StrEnum):
    LYRICS_WRITTEN = "lyrics_written"
    LYRICS_REPLACED = "lyrics_replaced"
    LRC_MOVED = "lrc_moved"
    LRC_RECYCLED = "lrc_recycled"
    SYNC_RUN = "sync_run"
    SCAN_RUN = "scan_run"
    RECONCILE_RUN = "reconcile_run"
    REVIEW_RESOLVED = "review_resolved"
    BACKUP_CREATED = "backup_created"
    BACKUP_RESTORED = "backup_restored"
    BACKUP_DELETED = "backup_deleted"
    SERVICE_DOWN = "service_down"
    SERVICE_RECOVERED = "service_recovered"
    MESSAGE_READ = "message_read"
    FILE_RECYCLED = "file_recycled"
    FILE_MOVED_TO_COLLECTION = "file_moved_to_collection"
    FILE_RENAMED_IN_COLLECTION = "file_renamed_in_collection"
    FILE_TAGS_FIXED = "file_tags_fixed"
    LOG_LEVEL_RESTORED = "log_level_restored"
    PLEX_NOTIFIED = "plex_notified"
    TASK_FAILED = "task_failed"
    ROOT_FOLDER_REMOVED = "root_folder_removed"
    FILE_REPLACED = "file_replaced"
    LYRICS_CAPTURED = "lyrics_captured"
    DISCARD_RESTORED = "discard_restored"
    DISCARD_DELETED = "discard_deleted"
    EMPTY_FOLDER_REMOVED = "empty_folder_removed"
    LYRICS_LOOKUP_RUN = "lyrics_lookup_run"
    API_KEY_REGENERATED = "api_key_regenerated"
    WEBHOOK_TOKEN_REGENERATED = "webhook_token_regenerated"
    SIGN_IN_REMOVED = "sign_in_removed"
    LYRICS_EDITED = "lyrics_edited"
    EMBEDDED_LYRICS_CHANGED = "embedded_lyrics_changed"
    FILE_DELETED = "file_deleted"
    LRC_DELETED = "lrc_deleted"
    RECYCLE_BIN_TURNED_OFF = "recycle_bin_turned_off"
