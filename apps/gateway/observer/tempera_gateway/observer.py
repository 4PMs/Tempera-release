"""Observer extension contract."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
import importlib
from typing import Any, Mapping
import warnings

from .event import Event


@dataclass(frozen=True)
class RawObservation:
    timestamp: datetime
    actor: str
    source: str
    kind: str
    action: str
    target: str
    facts: Mapping[str, Any] = field(default_factory=dict)


def normalize_attributes(attributes: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize shared event attributes before constructing an ``Event``.

    Ports are represented as integers in normalized events. Invalid values are
    retained for the evaluator's defensive handling and reported as warnings.
    """
    normalized = dict(attributes)
    if "port" in normalized and normalized["port"] is not None:
        try:
            normalized["port"] = int(normalized["port"])
        except (TypeError, ValueError):
            warnings.warn(
                f"invalid port value ignored during normalization: {normalized['port']!r}",
                UserWarning,
                stacklevel=2,
            )
    return normalized


class Observer(ABC):
    """Normalizes source facts without evaluating their meaning."""

    @abstractmethod
    def normalize(self, run_id: str, observation: RawObservation, *, seq: int) -> Event:
        raise NotImplementedError


def load_observer(reference: str, options: Mapping[str, Any] | None = None) -> Observer:
    """Instantiate an observer plugin from ``module:attribute`` configuration."""
    module_name, separator, attribute_name = reference.partition(":")
    if not separator or not module_name or not attribute_name:
        raise ValueError("observer reference must use module:attribute format")
    observer_type = getattr(importlib.import_module(module_name), attribute_name)
    if not isinstance(observer_type, type) or not issubclass(observer_type, Observer):
        raise TypeError(f"configured plugin must implement Observer: {reference}")
    observer = observer_type(**dict(options or {}))
    return observer

