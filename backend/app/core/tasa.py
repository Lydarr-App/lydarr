from __future__ import annotations
import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from app.core.registro import get_logger
from app.core.settings_store import RETRY_BACKOFF_CEILING_S

log = get_logger("RequestQueue")


def backoff_delay(base_s: float, attempt: int) -> float:
    return min(base_s * 2**attempt, RETRY_BACKOFF_CEILING_S)


class SequentialRateLimiter:
    def __init__(self, min_interval_s: float) -> None:
        self.min_interval_s = min_interval_s
        self._lock = asyncio.Lock()
        self._last_finished: float | None = None

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        async with self._lock:
            if self._last_finished is not None:
                elapsed = time.monotonic() - self._last_finished
                pending = self.min_interval_s - elapsed
                if pending > 0:
                    log.trace(
                        "Sequential queue: waited %.0f ms before dispatch (policy %.0f ms)",
                        pending * 1000,
                        self.min_interval_s * 1000,
                    )
                    await asyncio.sleep(pending)
            try:
                yield
            finally:
                self._last_finished = time.monotonic()

    def reset(self) -> None:
        self._last_finished = None
