from __future__ import annotations
import re
import unicodedata
from difflib import SequenceMatcher
from app.core.settings_store import get_app_settings

_TRAILING_SUFFIX = re.compile("\\s*[(\\[][^()\\[\\]]*[)\\]]\\s*$")
LIGATURES = {"œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE", "ß": "ss"}


def normalize_text(value: str) -> str:
    if not value:
        return ""
    expanded = "".join((LIGATURES.get(char, char) for char in value))
    decomposed = unicodedata.normalize("NFKD", expanded)
    without_marks = "".join(
        (char for char in decomposed if not unicodedata.combining(char))
    )
    spaced = "".join(
        (
            char if char.isalnum() or char.isspace() else " "
            for char in without_marks.lower()
        )
    )
    return " ".join(spaced.split())


def strip_trailing_suffixes(value: str) -> str:
    result = value.strip()
    while True:
        candidate = _TRAILING_SUFFIX.sub("", result).strip()
        if not candidate or candidate == result:
            return result
        result = candidate


def normalize_title(value: str) -> str:
    return normalize_text(strip_trailing_suffixes(value))


def artist_matches(
    expected: str, candidate: str, *, min_length: int | None = None
) -> bool:
    settings = get_app_settings()
    limit = settings.artist_min_match_length if min_length is None else min_length
    normalized_expected = normalize_text(expected)
    normalized_candidate = normalize_text(candidate)
    if not normalized_expected or not normalized_candidate:
        return False
    if normalized_expected == normalized_candidate:
        return True
    if min(len(normalized_expected), len(normalized_candidate)) < limit:
        return False
    return _contains_as_words(
        normalized_candidate, normalized_expected
    ) or _contains_as_words(normalized_expected, normalized_candidate)


def title_matches(
    expected: str,
    candidate: str,
    *,
    threshold: float | None = None,
    min_length: int | None = None,
) -> bool:
    settings = get_app_settings()
    limit = (
        settings.title_min_length_for_similarity if min_length is None else min_length
    )
    minimum_ratio = (
        settings.title_similarity_threshold if threshold is None else threshold
    )
    normalized_expected = normalize_title(expected)
    normalized_candidate = normalize_title(candidate)
    if not normalized_expected or not normalized_candidate:
        return False
    if normalized_expected == normalized_candidate:
        return True
    if min(len(normalized_expected), len(normalized_candidate)) < limit:
        return False
    return _ratio(normalized_expected, normalized_candidate) >= minimum_ratio


def _contains_as_words(haystack: str, needle: str) -> bool:
    words = haystack.split()
    target = needle.split()
    if not target or len(target) > len(words):
        return False
    return any(
        (
            words[start : start + len(target)] == target
            for start in range(len(words) - len(target) + 1)
        )
    )


def _ratio(normalized_expected: str, normalized_candidate: str) -> float:
    return SequenceMatcher(
        None, normalized_expected, normalized_candidate, autojunk=False
    ).ratio()
