"""Durable gateway evidence artifacts for one observer run."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from threading import Lock
from typing import Any, Mapping

from .event import Event
from .lifecycle import LifecycleEvent


_STAGE_ORDER = {"proposed": 0, "policy_decision": 1, "executed": 2, "observed": 3}


def _atomic_json(path: Path, value: Any) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


class EvidenceStore:
    def __init__(self, root: Path, run_id: str, *, upstream: str) -> None:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", run_id):
            raise ValueError("run_id must be 1-100 safe filename characters")
        self.run_id = run_id
        self.run_dir = Path(root) / run_id
        self.config_path = self.run_dir / "config.json"
        self.events_path = self.run_dir / "events.jsonl"
        self.lifecycle_path = self.run_dir / "lifecycle.jsonl"
        self.status_path = self.run_dir / "status.json"
        self._upstream = upstream
        self._lock = Lock()
        self._finalized = False

    def initialize(self) -> None:
        self.run_dir.mkdir(parents=True, exist_ok=False)
        started_at = datetime.now(timezone.utc).isoformat()
        _atomic_json(self.config_path, {
            "run_id": self.run_id,
            "service": "gateway_observer",
            "upstream": self._upstream,
            "started_at": started_at,
        })
        self.events_path.touch()
        self.lifecycle_path.touch()
        self.write_status("starting")

    def write_status(self, state: str, **details: Any) -> None:
        _atomic_json(self.status_path, {
            "run_id": self.run_id,
            "service": "gateway_observer",
            "state": state,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            **details,
        })

    def append_event(self, event: Event) -> None:
        if self._finalized:
            raise RuntimeError("evidence store is finalized")
        if event.run_id != self.run_id:
            raise ValueError("event run_id does not match evidence run")
        self._append(self.events_path, event.to_dict())

    def append_lifecycle(self, event: LifecycleEvent) -> None:
        if self._finalized:
            raise RuntimeError("evidence store is finalized")
        if event.run_id != self.run_id:
            raise ValueError("lifecycle run_id does not match evidence run")
        self._append(self.lifecycle_path, event.to_dict())

    def _append(self, path: Path, value: Mapping[str, Any]) -> None:
        line = json.dumps(dict(value), ensure_ascii=False, default=str) + "\n"
        with self._lock, path.open("a", encoding="utf-8") as stream:
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())

    def finalize(self) -> None:
        with self._lock:
            if self._finalized:
                return
            events = [
                json.loads(line) for line in self.events_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            events.sort(key=lambda item: int(item["seq"]))
            self.events_path.write_text(
                "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in events),
                encoding="utf-8",
            )
            lifecycle = [
                json.loads(line)
                for line in self.lifecycle_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            lifecycle.sort(key=lambda item: (
                int(item["seq"]),
                _STAGE_ORDER.get(str(item.get("stage")), 99),
            ))
            self.lifecycle_path.write_text(
                "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in lifecycle),
                encoding="utf-8",
            )
            self._finalized = True
        self.write_status("stopped", event_count=len(events), lifecycle_count=len(lifecycle))

