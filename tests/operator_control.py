"""Open the Console as the operator, the way the Windows launcher does (docs/guides/operator-control.md).

Since the Console login was removed (3a2cd3d), a non-read-only /api request needs the operator control session: the launcher
passes a one-time token in TEMPERA_CONTROL_TOKEN and opens `/start?control=<token>`, which the Console exchanges once for an
HttpOnly session cookie. Tests that predate the gate sent write requests without that session and got 403. This helper
redeems a test-only launcher token through that same path. It never turns the gate off: TEMPERA_CONTROL_GATE is removed
from the environment so the app runs under the gate a deployment with the gate on enforces.
"""
import importlib
import os
import sys

from fastapi.testclient import TestClient

LAUNCHER_TOKEN = "test-only-launcher-token"
COOKIE = "tempera_control"


def load_operator_console(**client_options):
    """(app module, TestClient holding the operator session). Set TEMPERA_STATE/INPUT/KEYS before calling."""
    os.environ["TEMPERA_CONTROL_GATE"] = "on"
    os.environ["TEMPERA_CONTROL_TOKEN"] = LAUNCHER_TOKEN      # read (and removed) by the app at import
    loaded = sys.modules.get("console.backend.app")
    app = importlib.reload(loaded) if loaded else importlib.import_module("console.backend.app")
    os.environ.pop("TEMPERA_CONTROL_GATE", None)      # read at import; do not leak "on" into later tests
    client = TestClient(app.app, **client_options)
    redeemed = client.get(f"/start?control={LAUNCHER_TOKEN}")
    if COOKIE not in client.cookies:
        raise AssertionError(f"launcher token was not redeemed for an operator session ({redeemed.status_code})")
    return app, client
