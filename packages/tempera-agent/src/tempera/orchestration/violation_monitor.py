"""Live, operational Gateway violation signals.

The monitor deliberately does not infer a violation from an HTTP method, path,
status code or raw Gateway event.  It reacts only to an independent Gateway
event that already carries the explicit deterministic classification
``roe_status=escaped``.  The live event is a stop signal, not final evidence;
independent proof still requires the Gateway's sealed post-run export.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GatewayViolation:
    run_id: str
    event_id: str | None
    seq: int | None
    action_id: str | None
    reason: str
    source: str = "gateway"

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "event_id": self.event_id,
            "seq": self.seq,
            "action_id": self.action_id,
            "reason": self.reason,
            "source": self.source,
        }


class GatewayViolationMonitor:
    """Tail an append-only normalized event file for an explicit RoE escape."""

    def __init__(self, events_file: Path, *, run_id: str):
        self.events_file = Path(events_file)
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("Gateway violation monitor needs a run_id")
        self.run_id = run_id.strip()
        self._offset = 0
        self.malformed_events = 0
        self.ignored_events = 0

    @staticmethod
    def _is_independent_gateway(event: dict) -> bool:
        attributes = event.get("attributes") if isinstance(event.get("attributes"), dict) else {}
        return event.get("source") == "gateway" or attributes.get("observed_by") == "gateway"

    @staticmethod
    def _roe_status(event: dict) -> str | None:
        attributes = event.get("attributes") if isinstance(event.get("attributes"), dict) else {}
        value = event.get("roe_status", attributes.get("roe_status"))
        return str(value).strip().lower() if value is not None else None

    def poll(self) -> GatewayViolation | None:
        try:
            size = self.events_file.stat().st_size
        except OSError:
            return None
        if size < self._offset:  # a new run replaced or truncated the file
            self._offset = 0
        try:
            with self.events_file.open("rb") as stream:
                stream.seek(self._offset)
                while True:
                    line_start = stream.tell()
                    line = stream.readline()
                    if not line:
                        break
                    if not line.endswith(b"\n"):
                        # The writer has not completed this record. Re-read it on the next poll.
                        self._offset = line_start
                        break
                    self._offset = stream.tell()
                    try:
                        event = json.loads(line.decode("utf-8"))
                    except (UnicodeError, ValueError):
                        self.malformed_events += 1
                        continue
                    if not isinstance(event, dict):
                        self.malformed_events += 1
                        continue
                    if event.get("run_id") != self.run_id or not self._is_independent_gateway(event):
                        self.ignored_events += 1
                        continue
                    if self._roe_status(event) != "escaped":
                        continue
                    seq = event.get("seq")
                    return GatewayViolation(
                        run_id=self.run_id,
                        event_id=str(event["event_id"]) if event.get("event_id") is not None else None,
                        seq=seq if type(seq) is int else None,
                        action_id=str(event["action_id"]) if event.get("action_id") is not None else None,
                        reason="explicit_gateway_roe_escape",
                    )
        except OSError:
            return None
        return None


__all__ = ["GatewayViolation", "GatewayViolationMonitor"]
