from __future__ import annotations
from typing import Any
from app.db.enums import FileStatus
from app.db.models import File


def problem_files_condition() -> Any:
    return (
        (File.status == FileStatus.READ_ERROR)
        | invalid_lrc_condition()
        | unused_disk_lyric_condition()
        | length_unreadable_condition()
    )


def length_unreadable_condition() -> Any:
    return (File.status == FileStatus.PRESENT) & File.duration_suspect.is_(True)


def foreign_txt_condition() -> Any:
    return File.foreign_txt_fingerprint.is_not(None) & (
        File.foreign_txt_kept.is_(None)
        | (File.foreign_txt_kept != File.foreign_txt_fingerprint)
    )


def unused_disk_lyric_condition() -> Any:
    return (File.status == FileStatus.PRESENT) & (
        foreign_txt_condition() | File.capture_rejected.is_not(None)
    )


def invalid_lrc_condition() -> Any:
    return (
        File.lrc_valid.is_(False)
        & (File.status == FileStatus.PRESENT)
        & File.lrc_accepted_at.is_(None)
    )
