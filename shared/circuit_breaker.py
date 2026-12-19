"""Async Circuit Breaker and retry/backoff helper."""
from __future__ import annotations

import asyncio
import enum
import time
from typing import Awaitable, Callable, TypeVar

T = TypeVar("T")


class CircuitState(enum.Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreakerOpenError(RuntimeError):
    """Raised when a call is blocked because the circuit breaker is open."""


class AsyncCircuitBreaker:
    def __init__(
        self,
        name: str,
        failure_threshold: int = 3,
        recovery_timeout: float = 15.0,
    ) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.opened_at = 0.0
        self._lock = asyncio.Lock()

    async def call(self, fn: Callable[[], Awaitable[T]]) -> T:
        async with self._lock:
            if self.state == CircuitState.OPEN:
                if (time.monotonic() - self.opened_at) >= self.recovery_timeout:
                    self.state = CircuitState.HALF_OPEN
                else:
                    raise CircuitBreakerOpenError(
                        f"Circuit breaker '{self.name}' is OPEN"
                    )

        try:
            result = await fn()
        except Exception:
            async with self._lock:
                self.failure_count += 1
                if (
                    self.state == CircuitState.HALF_OPEN
                    or self.failure_count >= self.failure_threshold
                ):
                    self.state = CircuitState.OPEN
                    self.opened_at = time.monotonic()
            raise

        async with self._lock:
            self.failure_count = 0
            self.state = CircuitState.CLOSED
        return result


async def retry_with_backoff(
    fn: Callable[[], Awaitable[T]],
    attempts: int = 3,
    base_delay: float = 0.15,
    max_delay: float = 1.5,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
) -> T:
    last_exc: BaseException | None = None
    for attempt in range(attempts):
        try:
            return await fn()
        except retry_on as exc:
            last_exc = exc
            if attempt == attempts - 1:
                raise
            delay = min(max_delay, base_delay * (2**attempt))
            await asyncio.sleep(delay)
    assert last_exc is not None
    raise last_exc
