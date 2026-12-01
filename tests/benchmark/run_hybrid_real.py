"""Rules vs rules+model on the 25-case set, with a real model. Every body is synthetic; the key is read from the environment only.

PYTHONPATH=packages/tempera-agent/src:. python -m tests.benchmark.run_hybrid_real
"""
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from tempera.agent.provider import DeepSeekProvider
from tests.benchmark.run_verification import evaluate

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
provider = DeepSeekProvider(api_key=os.environ["DEEPSEEK_API_KEY"])
rules, hybrid = evaluate(), evaluate(provider=provider)
keys = ("verified", "refuted", "inconclusive", "false_verified", "precision_of_verified", "verification_recall",
        "end_to_end_recall", "inconclusive_rate")
print(json.dumps({"model": provider.model,
                  "rules_only": {k: rules[k] for k in keys},
                  "hybrid": {k: hybrid[k] for k in keys},
                  "extra_cost": hybrid["verification_cost"],
                  "changed": {c: [rules["per_case"][c], v] for c, v in hybrid["per_case"].items() if rules["per_case"][c] != v}},
                 indent=1))
