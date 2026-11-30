"""Gateway HTTP API for offline detection replay receipts."""
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI
from console.contracts.defense_replay import ReplayInput
from . import defense_history

EXPORTS = Path("/observations")


@asynccontextmanager
async def lifespan(_app):
    defense_history.recover(EXPORTS)
    yield


app = FastAPI(docs_url=None, redoc_url=None, lifespan=lifespan)


@app.get("/health")
def health():
    return {"ready": True}


@app.put("/defense-replays/{run_id}")
def replay(run_id: UUID, body: ReplayInput):
    return defense_history.execute(EXPORTS, str(run_id), body)


@app.get("/defense-replays")
def replay_history():
    return defense_history.recent(EXPORTS)


@app.get("/defense-replays/{run_id}")
def replay_receipt(run_id: UUID):
    return defense_history.receipt(EXPORTS, str(run_id))
