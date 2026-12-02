"""Rules vs rules+model on the synthetic verification set, using the Console's saved DeepSeek profile.

Runs in a one-off container of the Console image with the Console's volumes mounted read-only (/state, /keys) and this
repository's tests/ mounted. The key is decrypted in memory the way the Console does it, handed to the provider and never
printed or written.

    docker run --rm -v <project>_console-data:/state:ro -v <project>_provider-keys:/keys:ro -v <repo>/tests:/work/tests:ro \
        -e PYTHONPATH=/opt/tempera/packages/tempera-agent/src:/work <image> python -m tests.benchmark.run_hybrid_saved_profile 3
"""
import json
import sqlite3
import sys
from pathlib import Path

from cryptography.fernet import Fernet

from tempera.agent.provider import DeepSeekProvider
from tests.benchmark.run_verification import evaluate

KEYS = ("verified", "refuted", "inconclusive", "false_verified", "precision_of_verified", "recall_of_verifiable",
        "recall_of_all_real", "inconclusive_rate", "decision_matches_expected", "decision_mismatches")


def _provider():
    db = sqlite3.connect("file:/state/console.db?mode=ro&immutable=1", uri=True)
    row = db.execute("SELECT secret, model FROM llm_providers WHERE provider='deepseek' ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise SystemExit("no saved DeepSeek profile")
    cipher = Fernet(Path("/keys/provider.key").read_bytes())
    return DeepSeekProvider(api_key=cipher.decrypt(row[0]).decode(), model=row[1])


def main(reps: int) -> None:
    provider = _provider()
    rules = evaluate()
    runs = []
    for rep in range(1, reps + 1):
        hybrid = evaluate(provider=provider)
        runs.append({"rep": rep, **{k: hybrid.get(k) for k in KEYS}, "cost": hybrid.get("verification_cost"),
                     "changed": {case: [rules["per_case"][case], value] for case, value in hybrid["per_case"].items()
                                 if rules["per_case"][case] != value}})
    print(json.dumps({"model_requested": provider.model, "rules_only": {k: rules.get(k) for k in KEYS},
                      "hybrid_runs": runs}, indent=1, default=str))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
