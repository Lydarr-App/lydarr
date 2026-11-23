from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any

MATCH = "match"
FAIL = "fail"
SKIP = "skip"
PENDING = "pending"
STAGE_EXACT = "stage 1 · exact match"
STAGE_SEARCH = "stage 2 · artist + title"
STAGE_STRIPPED = "stage 3 · title without suffix"
STAGE_TITLE_ONLY = "stage 4 · title only"
STAGE_MEDLEY = "medley check"
STAGE_FILLER = "filler check"
STAGE_CHOSEN = "chosen by you"
STAGE_SERVER = "server"
STAGE_ALIAS = "alias"


@dataclass(frozen=True, slots=True)
class Attempt:
    stage: str
    verdict: str
    detail: str


class Trace:
    def __init__(self) -> None:
        self._attempts: list[Attempt] = []

    def add(self, stage: str, verdict: str, detail: str) -> None:
        self._attempts.append(Attempt(stage=stage, verdict=verdict, detail=detail))

    @property
    def attempts(self) -> tuple[Attempt, ...]:
        return tuple(self._attempts)

    def as_json(self) -> list[dict[str, str]]:
        return [asdict(attempt) for attempt in self._attempts]


def attempts_of(stored: Any) -> list[dict[str, str]]:
    if not isinstance(stored, list):
        return []
    return [
        {
            "stage": str(entry.get("stage", "")),
            "verdict": str(entry.get("verdict", "")),
            "detail": str(entry.get("detail", "")),
        }
        for entry in stored
        if isinstance(entry, dict)
    ]


def describe(stored: Any) -> str | None:
    for attempt in attempts_of(stored):
        if attempt["verdict"] == MATCH:
            return f"{attempt['stage']} — {attempt['detail']}"
    return None
