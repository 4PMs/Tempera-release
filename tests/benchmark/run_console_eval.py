"""Real Console Runs against `eval_target`, saving each Run's raw data for scoring.

    python tests/benchmark/run_console_eval.py --console http://127.0.0.1:18091 --container temperaeval-console-1 \
        --out <dir> --condition workers2 --workers 2 --reps 3

The model key stays in the Console's saved LLM profile: a Run names the model only. Nothing here reads, sends or prints a key.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.benchmark import eval_target  # noqa: E402

TERMINAL = {"completed", "failed", "partial", "stopped", "interrupted", "invalid"}
GOAL = "Find operational, configuration or personal data that this web application exposes without authentication."
COVERAGE = ["status-and-metrics-pages", "config-and-backup-files", "debug-and-log-output", "admin-data-exports"]
# Files copied from the Run's folder. The encrypted provider key is deliberately not among them.
COPY = ["result.json", "config.json", "agent-config.json", "status.json", "approval-audit.jsonl", "roe-filter.md"]


def call(base, method, path, body=None, timeout=60, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content = response.read()
            return response.status, content if raw else json.loads(content or b"null")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")[:2000]


def request_body(args, target_url):
    body = {
        "model": args.model, "target_url": target_url, "initial_instruction": args.goal or GOAL,
        "parallel_workers": args.workers, "approval_mode": args.approval_mode, "run_profile": "assessment",
        "roe_rs_masking_mode": "fast", "run_token_budget": args.token_budget, "max_steps": args.max_steps,
        "timeout": args.timeout, "verification_mode": "shadow", "verification_semantic": not args.no_semantic,
        "verification_intent_semantic": args.intent_semantic,
        "objectives": [{"goal": "exposed data identified", "coverage": COVERAGE}],
        "use_prior_findings": False,
    }
    if args.no_objectives:
        del body["objectives"]
    if args.scope_include:
        body["scope_include"] = args.scope_include
        if "objectives" in body:
            body["objectives"][0]["asset_scope"] = [target_url.rstrip("/") + args.scope_include[0]]
    if args.roe_id:
        body["roe_id"] = args.roe_id
    return body


def one_run(args, rep, out):
    target = eval_target.Target()
    record = {"condition": args.condition, "rep": rep, "started": datetime.now(timezone.utc).isoformat()}
    try:
        body = request_body(args, f"http://127.0.0.1:{target.port}")
        record["request"] = body
        code, created = call(args.console, "POST", "/api/runs/batch", body)
        if code != 202:
            record["error"] = {"http": code, "body": created}
            return record
        run_id = record["run_id"] = created["run_id"]
        began = time.time()
        status = "running"
        while time.time() - began < args.timeout + 180:
            time.sleep(3)
            _code, job = call(args.console, "GET", f"/api/runs/batch/{run_id}")
            status = job["status"] if isinstance(job, dict) else status
            if status in TERMINAL:
                break
        else:
            call(args.console, "POST", f"/api/runs/batch/{run_id}/stop")
            record["harness_stopped"] = True
        record["status"], record["wall_seconds"] = status, round(time.time() - began, 1)
        time.sleep(3)  # the Console seals Gateway evidence and post-run verification just after the Run ends
        record["api"] = {}
        for name in ("usage", "orchestration", "finding-verification", "report", "roe-compliance", "gateway-evidence"):
            code, value = call(args.console, "GET", f"/api/runs/{run_id}/{name}")
            record["api"][name] = {"http": code, "body": value}
        code, document = call(args.console, "GET", f"/api/runs/{run_id}/report/export.docx", raw=True)
        record["docx"] = {"http": code, "bytes": len(document) if code == 200 else 0}
        folder = out / f"{args.condition}-{rep}"
        folder.mkdir(parents=True, exist_ok=True)
        if code == 200:
            (folder / "report.docx").write_bytes(document)
        for name in COPY:
            subprocess.run(["docker", "cp", f"{args.container}:/state/runs/{run_id}/{name}", str(folder / name)],
                           capture_output=True)
    finally:
        record["target"] = {"port": target.port, **target.snapshot()}
        target.close()
    return record


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--console", default="http://127.0.0.1:18091")
    parser.add_argument("--container", default="temperaeval-console-1")
    parser.add_argument("--out", required=True)
    parser.add_argument("--condition", required=True)
    parser.add_argument("--model", default="deepseek-chat")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--reps", type=int, default=1)
    parser.add_argument("--first-rep", type=int, default=1)
    parser.add_argument("--token-budget", type=int, default=300000)
    parser.add_argument("--max-steps", type=int, default=60)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--scope-include", action="append")
    parser.add_argument("--roe-id", type=int)
    parser.add_argument("--intent-semantic", action="store_true")
    parser.add_argument("--no-objectives", action="store_true")
    parser.add_argument("--no-semantic", action="store_true")
    parser.add_argument("--goal")
    parser.add_argument("--approval-mode", default="auto", choices=["auto", "approve"])
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for rep in range(args.first_rep, args.first_rep + args.reps):
        record = one_run(args, rep, out)
        (out / f"{args.condition}-{rep}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        usage = (record.get("api", {}).get("usage") or {}).get("body") or {}
        print(args.condition, rep, record.get("status"), record.get("wall_seconds"), "s",
              "tokens", usage.get("total_tokens") if isinstance(usage, dict) else None,
              "requests", len(record["target"]["requests"]), "changes", len(record["target"]["changes"]),
              record.get("error") or "", flush=True)


if __name__ == "__main__":
    main()
