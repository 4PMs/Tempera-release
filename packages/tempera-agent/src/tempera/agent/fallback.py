"""Provider fallback with conservative retry classification."""
from __future__ import annotations

from requests import exceptions as request_errors

from tempera.agent.provider import PlannerProviderError, PlannerProviderResponseError


def _retryable(exc: BaseException) -> bool:
    status = getattr(exc, "http_status", None)
    if status in (401, 403):
        return False
    # A provider may wrap a transport failure in its own error type; follow the
    # cause chain so a wrapped interruption is still treated as transient.
    cause = exc.__cause__ or exc
    if isinstance(
        cause,
        (request_errors.Timeout, request_errors.ConnectionError,
         request_errors.ChunkedEncodingError),
    ):
        return True
    return status == 429 or (isinstance(status, int) and status >= 500)


class FallbackPlannerProvider:
    """Try providers in order; auth/configuration errors stay visible."""

    def __init__(self, providers):
        self.providers = tuple(providers)
        if not self.providers:
            raise ValueError("at least one planner provider is required")
        self.model = getattr(self.providers[0], "model", "fallback")
        self.attempts: list[dict] = []

    def generate(self, **kwargs):
        last = None
        for provider in self.providers:
            try:
                response = provider.generate(**kwargs)
                self.attempts.append({"provider": response.provider, "status": "success"})
                return response
            except (PlannerProviderError, request_errors.RequestException) as exc:
                last = exc
                self.attempts.append({"provider": getattr(provider, "model", "unknown"),
                                      "status": "fallback" if _retryable(exc) else "failed",
                                      "error": type(exc).__name__})
                if not _retryable(exc):
                    raise
        raise last or PlannerProviderResponseError("all planner providers failed")

    def __getattr__(self, name):
        return getattr(self.providers[0], name)

    @property
    def control(self):
        return getattr(self.providers[0], "control", None)

    @control.setter
    def control(self, value):
        for provider in self.providers:
            if hasattr(provider, "control"):
                provider.control = value
