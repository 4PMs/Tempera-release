"""Fresh, disk-backed context envelopes for one specialist invocation."""
from __future__ import annotations

import json
import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4


class FreshContextStore:
    """Persist one immutable context snapshot per role/intent invocation."""

    def __init__(self, run_dir: Path):
        self.root = Path(run_dir) / "agent-contexts"
        self.root.mkdir(parents=True, exist_ok=True)

    def write(self, *, role: str, intent_id: int | str, context: dict) -> dict:
        context_id = uuid4().hex
        payload = {
            "context_id": context_id,
            "role": role,
            "intent_id": intent_id,
            "source": "persisted_task_snapshot",
            "context": context,
        }
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        payload["sha256"] = sha256(encoded).hexdigest()
        directory = self.root / role
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{intent_id}-{context_id}.json"
        with NamedTemporaryFile("wb", dir=directory, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
        os.replace(temporary, target)
        return {"context_id": context_id, "path": str(target), "sha256": payload["sha256"]}
