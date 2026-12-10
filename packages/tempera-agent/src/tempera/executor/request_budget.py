"""Thread-safe per-run and per-host HTTP request accounting."""
from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from urllib.parse import urlsplit

MAX_RETRIES = 5
MAX_RETRY_BACKOFF_SECONDS = 10.0
DEFAULT_MAX_RETRY_DELAY_SECONDS = 8.0
MAX_RETRY_DELAY_SECONDS = 30.0


class RequestBudgetError(RuntimeError):
    """Base class for requests blocked before the wire call."""

    stop_reason = "request_budget_exhausted"


class RequestBudgetExceeded(RequestBudgetError):
    """Configured run or host request cap was exhausted."""


class RequestBudgetStopped(RequestBudgetError):
    """The run's cancellation token was set."""

    stop_reason = "request_budget_stopped"


class RequestBudget:
    """Reserve every wire attempt and enforce host pacing atomically."""

    def __init__(
        self,
        *,
        max_requests: int | None = None,
        max_requests_per_host: int | None = None,
        min_interval_seconds: float = 0.0,
        max_retries: int = 0,
        retry_backoff_seconds: float = 0.0,
        max_retry_delay_seconds: float = DEFAULT_MAX_RETRY_DELAY_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        for name, value in (
            ("max_requests", max_requests),
            ("max_requests_per_host", max_requests_per_host),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                raise ValueError(f"{name} must be a positive integer or null")
        if (
            isinstance(max_retries, bool)
            or not isinstance(max_retries, int)
            or max_retries < 0
        ):
            raise ValueError("max_retries must be a non-negative integer")
        if max_retries > MAX_RETRIES:
            raise ValueError(f"max_retries must not exceed {MAX_RETRIES}")
        for name, value in (
            ("min_interval_seconds", min_interval_seconds),
            ("retry_backoff_seconds", retry_backoff_seconds),
            ("max_retry_delay_seconds", max_retry_delay_seconds),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a finite non-negative number")
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite")
            if value < 0:
                raise ValueError(f"{name} must not be negative")
        if retry_backoff_seconds > MAX_RETRY_BACKOFF_SECONDS:
            raise ValueError(
                f"retry_backoff_seconds must not exceed {MAX_RETRY_BACKOFF_SECONDS:g}"
            )
        if max_retry_delay_seconds > MAX_RETRY_DELAY_SECONDS:
            raise ValueError(
                f"max_retry_delay_seconds must not exceed {MAX_RETRY_DELAY_SECONDS:g}"
            )
        self.max_requests = max_requests
        self.max_requests_per_host = max_requests_per_host
        self.min_interval_seconds = float(min_interval_seconds)
        self.max_retries = int(max_retries)
        self.retry_backoff_seconds = float(retry_backoff_seconds)
        self.max_retry_delay_seconds = float(max_retry_delay_seconds)
        self._clock = clock
        self._sleeper = sleeper
        self._interruptible_retry_wait = sleeper is time.sleep
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._total_requests = 0
        self._requests_by_host: dict[str, int] = {}
        self._last_request_at: dict[str, float] = {}
        self._stopped = False
        self._stop_reason: str | None = None
        self._last_stop_reason: str | None = None

    @staticmethod
    def host_key(url: str) -> str:
        parsed = urlsplit(url)
        if not parsed.hostname or parsed.scheme not in {"http", "https"}:
            raise ValueError("request budget requires an absolute HTTP(S) URL")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return f"{parsed.hostname.lower()}:{port}"

    def acquire(self, url: str) -> None:
        """Wait for host pacing, then reserve exactly one upcoming wire call."""
        host = self.host_key(url)
        while True:
            with self._lock:
                if self._stopped:
                    raise RequestBudgetStopped(
                        f"request_budget_stopped: {self._stop_reason or 'stopped'}"
                    )
                if (
                    self.max_requests is not None
                    and self._total_requests >= self.max_requests
                ):
                    self._last_stop_reason = "request_budget_exhausted"
                    raise RequestBudgetExceeded(
                        "request_budget_exceeded: run request limit reached"
                    )
                host_count = self._requests_by_host.get(host, 0)
                if (
                    self.max_requests_per_host is not None
                    and host_count >= self.max_requests_per_host
                ):
                    self._last_stop_reason = "request_budget_exhausted"
                    raise RequestBudgetExceeded(
                        f"request_budget_exceeded: host request limit reached for {host}"
                    )
                wait_seconds = 0.0
                last_request_at = self._last_request_at.get(host)
                if last_request_at is not None and self.min_interval_seconds > 0:
                    wait_seconds = self.min_interval_seconds - (
                        self._clock() - last_request_at
                    )
                if wait_seconds <= 0:
                    self._total_requests += 1
                    self._requests_by_host[host] = host_count + 1
                    self._last_request_at[host] = self._clock()
                    return
            if self._interruptible_retry_wait:
                self._stop_event.wait(wait_seconds)
            else:
                self._sleeper(wait_seconds)

    def sleep_before_retry(
        self, retry_number: int, *, retry_after: float | None = None
    ) -> None:
        """Wait before a retry, honoring a server-supplied Retry-After when present."""
        delay = 0.0
        if self.retry_backoff_seconds > 0:
            delay = self.retry_backoff_seconds * (2 ** max(0, retry_number - 1))
        if retry_after is not None and math.isfinite(retry_after) and retry_after > 0:
            delay = max(delay, retry_after)
        delay = min(delay, self.max_retry_delay_seconds)
        if delay <= 0:
            return
        if self._interruptible_retry_wait:
            self._stop_event.wait(delay)
        else:
            self._sleeper(delay)

    def stop(self, reason: str = "stopped") -> None:
        with self._lock:
            self._stopped = True
            self._stop_reason = reason
            self._stop_event.set()

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "max_requests": self.max_requests,
                "max_requests_per_host": self.max_requests_per_host,
                "min_interval_seconds": self.min_interval_seconds,
                "max_retries": self.max_retries,
                "retry_backoff_seconds": self.retry_backoff_seconds,
                "max_retry_delay_seconds": self.max_retry_delay_seconds,
                "total_requests": self._total_requests,
                "requests_by_host": dict(sorted(self._requests_by_host.items())),
                "stopped": self._stopped,
                "stop_reason": self._stop_reason or self._last_stop_reason,
            }
