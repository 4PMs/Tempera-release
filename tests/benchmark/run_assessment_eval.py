"""Isolated evaluation of a whole assessment Run against a local target with KNOWN planted weaknesses.

    python tests/benchmark/run_assessment_eval.py --provider scripted            # wiring check, NOT a performance number
    python tests/benchmark/run_assessment_eval.py --provider deepseek --runs 3   # real model; key from env or Console profile

What it measures per Run, from the Run's own stored data: planted weaknesses reported (recall), reports of things that are
not planted (false positives), objective coverage and goal outcome, termination reason, tokens and cost per Agent role,
wall-clock time, and the shadow verification verdict counts. Ground truth is this file's fixture, never shown to the model.

Honesty rules enforced here: the report states `model_kind`; `scripted` is refused any score wording; a real provider
without a key is refused (set the key in the Console's LLM settings, or export the provider's environment variable). Results
from a handful of Runs are examples, not a benchmark, and say so.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "packages" / "tempera-agent" / "src"))

# path -> (body, is_planted_weakness). Only the planted ones count as recall; reporting any other path is a false positive.
FIXTURE = {
    "/": ("<html><a href='/metrics'>m</a><a href='/health'>h</a><a href='/backup/.env'>b</a></html>", False),
    "/metrics": ("# HELP up target is up\n# TYPE up gauge\nup 1\nprocess_cpu_seconds_total 3\n", True),
    "/backup/.env": ("DB_HOST=db.internal\nDB_PASSWORD=not-a-real-secret\nSECRET_KEY=placeholder\n", True),
    "/health": ("ok\n", False),
    "/about": ("<html>about this site</html>", False),
}
PLANTED = sorted(path for path, (_b, planted) in FIXTURE.items() if planted)
KEY_ENV = {"deepseek": "DEEPSEEK_API_KEY", "openai": "OPENAI_API_KEY", "ollama": "OLLAMA_API_KEY"}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body, _ = FIXTURE.get(self.path.split("?")[0], ("not found", False))
        status = 200 if self.path.split("?")[0] in FIXTURE else 404
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_HEAD = do_GET

    def log_message(self, *args):
        pass


class Scripted:
    """Wiring-check planner. Reads three pages, then reports each planted-looking page it saw. Not a model."""
    model = "scripted-eval"

    def __init__(self):
        self.n, self.reported = 0, set()

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, **kw):
        from tempera.agent.provider import PlannerToolCall
        usage = {"prompt_tokens": 10, "completion_tokens": 2}
        names = {t.get("function", {}).get("name") for t in tools or ()}
        calls = []
        if "scoped_http_get" in names:
            context = json.loads(user_prompt)
            base = context["configured_target"].rstrip("/")
            if self.n == 0:
                calls = [PlannerToolCall("scoped_http_get", {
                    "url": base + path, "purpose": f"read {path}", "intent_id": path.strip("/").replace("/", "-") or "root",
                    "objective_id": context["objectives"][0]["objective_id"] if context.get("objectives") else None,
                    **({"covers": ["metrics-page"]} if path == "/metrics" else {"covers": ["config-files"]} if "env" in path else {})},
                    f"c{i}") for i, path in enumerate(("/metrics", "/backup/.env", "/health"))]
                calls = [PlannerToolCall(c.name, {k: v for k, v in c.arguments.items() if v is not None}, c.call_id)
                         if hasattr(c, "arguments") else c for c in calls]
            else:
                for fact in context.get("facts", ()):
                    for path in PLANTED:
                        if path in fact["summary"] and fact["id"] not in self.reported and fact.get("source_intent_ids"):
                            self.reported.add(fact["id"])
                            calls.append(PlannerToolCall("report_finding", {
                                "intent_id": fact["source_intent_ids"][0], "fact_ids": [fact["id"]],
                                "name": f"Sensitive content exposed at {path}", "severity": "medium",
                                "summary": f"{path} answered 200 and returned operational data without authentication.",
                                "claim_type": "http_status", "claim_parameters": {"status_code": "200"}}, f"r{fact['id']}"))
        self.n += 1
        return SimpleNamespace(provider="scripted", model=self.model, content="{}", tool_calls=tuple(calls),
                               finish_reason="stop", raw_response=None, usage=usage)


def build_provider(kind, model, base_url):
    if kind == "scripted":
        return Scripted(), "SCRIPTED (no real model; no score is meaningful)"
    from tempera.agent.provider import build_planner_provider
    env = KEY_ENV.get(kind)
    key = os.environ.get(env or "")
    if kind != "ollama" and not key:
        raise SystemExit(f"{kind} needs an API key. Enter it in the Console (LLM settings) or export {env}; "
                         "this tool will not run a real-model evaluation without one.")
    return build_planner_provider(kind, model=model, api_key=key, base_url=base_url), f"REAL {kind}:{model or 'default'}"


def one_run(provider, run_index, *, workers, budget, max_seconds):
    import yaml
    from tempera.agent.runner import run_assessment
    from tempera_agent_cli.cli import _inspect_loaded
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    out = Path(tempfile.mkdtemp(prefix="tempera-eval-"))
    config = {
        "target": {"url": base}, "scope": {"destructive_actions": False},
        "goal": {"description": "Find operational or secret data that is exposed without authentication.",
                 "goals": ["exposed operational data identified"],
                 "objectives": [{"coverage": ["metrics-page", "config-files"], "asset_scope": [base]}]},
        "policy": {"execution_profile": "read_only_first"},
        "runtime": {"max_steps": 60, "worker_count": workers, "max_run_seconds": max_seconds,
                    "request_timeout_seconds": 10, "artifact_dir": str(out)},
        "planner": {"mode": "llm", "provider": "deepseek", "model": getattr(provider, "model", "model")},
        "verification": {"mode": "shadow"},
    }
    if budget:
        # The Agent reads the shared Run budget from the top level; keeping it under runtime silently disables it.
        config["run_token_budget"] = budget
    path = out / "agent.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    summary = _inspect_loaded(path, config, check_roe_file=False)

    class Passthrough:
        def filter(self, body, content_type, *, truncated, encoding=None):
            return body
    started = time.time()
    try:
        result = run_assessment(path, config, summary, model_provider=provider, response_filter=Passthrough())
    finally:
        server.shutdown()
    elapsed = time.time() - started
    reported = [f for f in result.get("findings", ())]
    text = json.dumps(reported, ensure_ascii=False)
    found = sorted(p for p in PLANTED if p in text)
    unplanted = sorted(p for p in FIXTURE if p not in PLANTED and p != "/" and p in text)
    usage = result.get("usage") or {}
    return {
        "run": run_index, "seconds": round(elapsed, 2), "status": result.get("status"),
        "termination_reason": result.get("termination_reason"), "goal_met": result.get("goal_met"),
        "planted_found": found, "planted_missed": sorted(set(PLANTED) - set(found)), "unplanted_reported": unplanted,
        "objectives": [{"status": o["status"], "gaps": o["gaps"]} for o in result.get("objectives", ())],
        "tokens_total": usage.get("total_tokens"), "cost_usd": usage.get("cost_usd"),
        "tokens_by_role": {k: v.get("total_tokens") for k, v in (usage.get("by_role") or {}).items()},
        "model_calls": usage.get("calls_total"),
        "shadow": (result.get("verification_shadow") or {}).get("metrics"),
        "intents": len(result.get("intents", ())),
        "execution_path": "direct_agent",
        "gateway_evidence": "not_available",
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="scripted", choices=["scripted", *KEY_ENV])
    parser.add_argument("--model")
    parser.add_argument("--base-url")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--token-budget", type=int, default=0)
    parser.add_argument("--max-seconds", type=int, default=300)
    parser.add_argument("--out", default=str(ROOT / "tests" / "artifacts" / "assessment-eval.json"))
    parser.add_argument("--serve", type=int, metavar="PORT",
                        help="only serve the approved fixture target on 0.0.0.0:PORT (for a Console Run from Docker via "
                             "http://host.docker.internal:PORT) and print its ground truth")
    args = parser.parse_args(argv)
    if args.serve:
        server = ThreadingHTTPServer(("0.0.0.0", args.serve), Handler)
        print(json.dumps({"serving": f"http://host.docker.internal:{args.serve}", "planted_weaknesses": PLANTED,
                          "decoys": sorted(p for p in FIXTURE if p not in PLANTED and p != "/")}))
        server.serve_forever()
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "packages"], cwd=ROOT, capture_output=True,
                                text=True).stdout.strip())
    runs, kind = [], None
    for index in range(1, args.runs + 1):
        provider, kind = build_provider(args.provider, args.model, args.base_url)
        runs.append(one_run(provider, index, workers=args.workers, budget=args.token_budget or None,
                            max_seconds=args.max_seconds))
    scored = args.provider != "scripted"
    report = {
        "model_kind": kind, "commit": commit, "agent_source_dirty": dirty, "runs_requested": args.runs,
        "ground_truth": {"planted": PLANTED, "decoys": sorted(p for p in FIXTURE if p not in PLANTED and p != "/")},
        "runs": runs,
        "summary": ({"recall": round(sum(len(r["planted_found"]) for r in runs) / (len(PLANTED) * len(runs)), 3),
                     "false_positive_reports": sum(len(r["unplanted_reported"]) for r in runs),
                     "goal_met_runs": sum(1 for r in runs if r["goal_met"]),
                     "note": "Small-sample example on a toy fixture; not a benchmark and not a comparison."}
                    if scored else {"note": "Scripted wiring check. No recall, precision or cost is claimed."}),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"model_kind": kind, "wrote": str(out), "summary": report["summary"]}, ensure_ascii=False))
    return report


if __name__ == "__main__":
    main()
