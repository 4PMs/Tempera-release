"""Domain-scoped dispatch for evidence correlation adapters."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Protocol


class EvidenceCorrelationAdapter(Protocol):
    """Correlate persisted effect records for one execution domain."""

    domain: str

    def correlate(
        self,
        effect_records: Iterable[Mapping[str, Any]],
        **context: Any,
    ) -> Any: ...


@dataclass(frozen=True)
class CorrelationDispatchResult:
    domain: str
    status: str
    result: Any | None = None
    error: str | None = None


class CorrelationAdapterRegistry:
    """Explicit, fail-closed registry for domain correlation adapters."""

    def __init__(self, adapters: Iterable[EvidenceCorrelationAdapter] = ()) -> None:
        registered: dict[str, EvidenceCorrelationAdapter] = {}
        for adapter in adapters:
            domain = adapter.domain
            if domain in registered:
                raise ValueError(f"duplicate correlation adapter for {domain!r}")
            registered[domain] = adapter
        self._adapters = MappingProxyType(registered)

    def correlate(
        self,
        domain: str,
        effect_records: Iterable[Mapping[str, Any]],
        **context: Any,
    ) -> CorrelationDispatchResult:
        adapter = self._adapters.get(domain)
        if adapter is None:
            return CorrelationDispatchResult(
                domain=domain,
                status="error",
                error=f"unknown correlation domain: {domain}",
            )
        try:
            result = adapter.correlate(effect_records, **context)
        except Exception as exc:  # noqa: BLE001 - adapter boundary must fail closed.
            return CorrelationDispatchResult(
                domain=domain,
                status="error",
                error=str(exc),
            )
        return CorrelationDispatchResult(
            domain=domain,
            status="completed",
            result=result,
        )
