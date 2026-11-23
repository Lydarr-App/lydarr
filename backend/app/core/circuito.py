from __future__ import annotations
import time
from enum import StrEnum
from app.core.registro import get_logger, mask_secrets
from app.core.settings_store import get_app_settings

log = get_logger("CircuitBreaker")


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(
        self,
        name: str,
        *,
        failure_threshold: int | None = None,
        probe_interval_s: float | None = None,
    ) -> None:
        self.name = name
        self._failure_threshold = failure_threshold
        self._probe_interval_s = probe_interval_s
        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._opened_at: float | None = None
        self._last_failure: str | None = None
        self.rate_limited_count = 0

    @property
    def state(self) -> CircuitState:
        waiting = self._state is CircuitState.OPEN and self._opened_at is not None
        if waiting and time.monotonic() - self._opened_at >= self._probe_interval:
            self._state = CircuitState.HALF_OPEN
            log.debug("%s: half-open, a real query will be attempted", self.name)
        return self._state

    @property
    def is_closed(self) -> bool:
        return self.state is CircuitState.CLOSED

    @property
    def known_down(self) -> bool:
        return self._state is not CircuitState.CLOSED

    @property
    def last_failure(self) -> str | None:
        return self._last_failure

    @property
    def consecutive_failures(self) -> int:
        return self._consecutive_failures

    @property
    def seconds_until_probe(self) -> float:
        if self._state is not CircuitState.OPEN or self._opened_at is None:
            return 0.0
        remaining = self._probe_interval - (time.monotonic() - self._opened_at)
        return max(0.0, remaining)

    def allow(self) -> bool:
        return self.state is not CircuitState.OPEN

    def record_success(self) -> None:
        if self._state is not CircuitState.CLOSED:
            elapsed = time.monotonic() - (self._opened_at or time.monotonic())
            log.info(
                "%s: probe query succeeded, circuit closed after %.0f s",
                self.name,
                elapsed,
            )
        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._opened_at = None
        self._last_failure = None

    def record_failure(self, reason: str | None = None) -> None:
        self._last_failure = mask_secrets(reason) if reason else reason
        self._consecutive_failures += 1
        if self.known_down:
            log.debug(
                "%s: still down after %d failures - %s",
                self.name,
                self._consecutive_failures,
                reason,
            )
            self._open()
            return
        if self._consecutive_failures >= self._threshold:
            log.error(
                "%s: %d consecutive failures, circuit open. Probing every %.0f s - %s",
                self.name,
                self._consecutive_failures,
                self._probe_interval,
                reason,
            )
            self._open()
            return
        log.debug(
            "%s: failure %d of %d before opening - %s",
            self.name,
            self._consecutive_failures,
            self._threshold,
            reason,
        )

    def record_rate_limited(self) -> None:
        self.rate_limited_count += 1
        log.debug(
            "%s: rate limit number %d, circuit stays closed",
            self.name,
            self.rate_limited_count,
        )

    def reset(self) -> None:
        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._opened_at = None
        self._last_failure = None
        self.rate_limited_count = 0

    def _open(self) -> None:
        self._state = CircuitState.OPEN
        self._opened_at = time.monotonic()

    @property
    def _threshold(self) -> int:
        if self._failure_threshold is not None:
            return self._failure_threshold
        settings = get_app_settings()
        own = getattr(settings, f"{self.name}_circuit_failure_threshold", None)
        return (
            own
            if isinstance(own, int) and own > 0
            else settings.circuit_failure_threshold
        )

    @property
    def _probe_interval(self) -> float:
        if self._probe_interval_s is not None:
            return self._probe_interval_s
        return get_app_settings().circuit_probe_interval_s

    def __repr__(self) -> str:
        return f"<CircuitBreaker {self.name} {self.state}>"


_BREAKERS: dict[str, CircuitBreaker] = {}


def get_circuit(name: str) -> CircuitBreaker:
    breaker = _BREAKERS.get(name)
    if breaker is None:
        breaker = CircuitBreaker(name)
        _BREAKERS[name] = breaker
    return breaker


def all_circuits() -> dict[str, CircuitBreaker]:
    return dict(_BREAKERS)


def reset_all_circuits() -> None:
    for breaker in _BREAKERS.values():
        breaker.reset()
