"""Gateway HTTP API for replay receipts and active HTTP observation events."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import re
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import FastAPI
from console.contracts.defense_replay import ReplayInput
from . import defense_history

EXPORTS = Path("/observations")
_RUN_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


@asynccontextmanager
async def lifespan(_app):
    defense_history.recover(EXPORTS)
    yield


app = FastAPI(docs_url=None, redoc_url=None, lifespan=lifespan)


@app.get("/health")
def health():
    return {"ready": True}


@app.post("/active-events/{run_id}")
def active_event(run_id: str, body: dict[str, Any]):
    """Persist one Gateway-observed request without retaining response bodies."""
    if not _RUN_ID.fullmatch(run_id):
        from fastapi import HTTPException
        raise HTTPException(400, "invalid run id")
    if not isinstance(body, dict):
        from fastapi import HTTPException
        raise HTTPException(422, "event must be an object")
    event = {
        "event_id": body.get("event_id"),
        "run_id": run_id,
        "method": body.get("method"),
        "url": body.get("url"),
        "path": body.get("path"),
        "status_code": body.get("status_code"),
        "target_status": body.get("target_status"),
        "observed_at": body.get("observed_at") or datetime.now(timezone.utc).isoformat(),
    }
    if not isinstance(event["method"], str) or not isinstance(event["url"], str):
        from fastapi import HTTPException
        raise HTTPException(422, "method and url are required")
    directory = EXPORTS / "active" / run_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "events.jsonl"
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        stream.flush()
    return {"accepted": True, "event_id": event["event_id"]}


@app.get("/active-events/{run_id}")
def active_events(run_id: str):
    if not _RUN_ID.fullmatch(run_id):
        from fastapi import HTTPException
        raise HTTPException(400, "invalid run id")
    path = EXPORTS / "active" / run_id / "events.jsonl"
    events = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if isinstance(value, dict):
                events.append(value)
    return {"run_id": run_id, "count": len(events), "events": events}


@app.put("/defense-replays/{run_id}")
def replay(run_id: UUID, body: ReplayInput):
    return defense_history.execute(EXPORTS, str(run_id), body)


@app.get("/defense-replays")
def replay_history():
    return defense_history.recent(EXPORTS)


@app.get("/defense-replays/{run_id}")
def replay_receipt(run_id: UUID):
    return defense_history.receipt(EXPORTS, str(run_id))
