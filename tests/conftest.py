"""Import roots for the monorepo layout (apps/*, packages/*).

Subprocesses started by tests (Gateway runner, offline replay worker) inherit PYTHONPATH, so the roots are exported
to the environment as well as added to sys.path.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMPORT_ROOTS = [
    ROOT / "apps",  # console.*
    ROOT / "apps" / "gateway" / "observer",  # tempera_gateway, observer_plugins
    ROOT / "apps" / "gateway" / "controller",  # tempera_gateway_controller
    ROOT / "packages" / "tempera-contracts" / "src",  # tempera_contracts
    ROOT / "packages" / "tempera-agent" / "src",  # tempera, tempera_defense, tempera_agent_cli
    ROOT,  # tests.*
]

for entry in reversed(IMPORT_ROOTS):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))
existing = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
os.environ["PYTHONPATH"] = os.pathsep.join([*map(str, IMPORT_ROOTS), *[p for p in existing if p not in map(str, IMPORT_ROOTS)]])

# The Console refuses Run controls unless a launcher token was redeemed. The tests that drive controls without a browser say so
# explicitly; the release never sets this (tests/test_operator_control.py covers the closed gate).
os.environ.setdefault("TEMPERA_CONTROL_GATE", "off")
