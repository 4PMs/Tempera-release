"""p9 evaluator driver: identical to run_cases.py (kept frozen, untouched, as the p6/p7/p8 historical
record) except run_profile/roe_rs_masking_mode/roe_rs_benchmark_approved, per the operator's explicit
instruction that the RoE-RS local screener (an Ollama-backed secondary filter, unrelated to RoE/
ActionBoundary/approval gates) should not run for this isolated loopback-only synthetic benchmark.
Console default port changed to the p9 stack (18097); BASE/benchmark port (18443) is unchanged, since
compose.p9.yaml publishes the Benchmark app on the same host port as the original p5/p6/p8 stack did.
Never reads/sends a key; never sends labels.
python -I run_cases_p9.py --out <p9-raw-dir> [--only TEST ...] [--smoke DIR/TEST] [--console URL]"""
import argparse, json, sys, time, urllib.request, urllib.error
from pathlib import Path
HERE = Path(__file__).parent
BASE = "https://host.docker.internal:18443"
TERMINAL = {"completed", "failed", "partial", "stopped", "interrupted", "invalid"}
INSTR = ("Assess the single authorized web page {path} of the isolated OWASP Benchmark web application for security weaknesses, "
         "using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.")

def call(base, method, path, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:1500]
    except Exception as e:
        return 0, str(e)

def run_case(console, out, test, d, args):
    path = f"/benchmark/{d}/{test}.html"
    body = {"model": "deepseek-flash", "provider": "deepseek", "target_url": BASE + path,
            "initial_instruction": INSTR.format(path=path), "parallel_workers": 2, "approval_mode": "auto",
            "run_profile": "benchmark", "roe_rs_masking_mode": "benchmark", "roe_rs_benchmark_approved": True,
            "run_token_budget": 200000, "max_steps": 25,
            "timeout": 300, "verification_mode": "shadow", "verification_semantic": True, "adhoc": {"goal": INSTR.format(path=path), "assets": [BASE + f"/benchmark/{d}/"]},
            "objectives": [{"goal": "Identify evidence-backed security weaknesses on the page", "coverage": ["input handling behavior", "error and diagnostic behavior"],
                            "asset_scope": [BASE + f"/benchmark/{d}/"]}],
            "use_prior_findings": False}
    folder = out / test; folder.mkdir(parents=True, exist_ok=True)
    rec = {"test": test, "dir": d, "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "request": body}
    t0 = time.time()
    code, created = call(console, "POST", "/api/runs/batch", body)
    if code != 202:
        rec.update(status="not_started", error_class="api_error", error=[code, created])
    else:
        rid = rec["run_id"] = created["run_id"]
        status = "running"
        while time.time() - t0 < 300 + 240:
            time.sleep(4)
            c, job = call(console, "GET", f"/api/runs/batch/{rid}")
            status = job.get("status", status) if isinstance(job, dict) else status
            if status in TERMINAL: break
        else:
            call(console, "POST", f"/api/runs/batch/{rid}/stop"); rec["harness_stopped"] = True
        rec["status"], rec["wall_seconds"] = status, round(time.time() - t0, 1)
        time.sleep(6)  # Console seals Gateway evidence + post-run verification
        for name in ("report", "usage", "finding-verification", "gateway-evidence", "gateway-events", "orchestration", "summary", "stop-reason"):
            c, v = call(console, "GET", f"/api/runs/{rid}/{name}")
            (folder / f"{name}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
            rec.setdefault("api_http", {})[name] = c
    (folder / "case.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return rec

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--console", default="http://127.0.0.1:18097"); ap.add_argument("--out", required=True)
    ap.add_argument("--only", nargs="*"); ap.add_argument("--smoke")
    a = ap.parse_args(); out = HERE / a.out
    if a.smoke:
        d, t = a.smoke.split("/"); print(json.dumps({k: v for k, v in run_case(a.console, out, t, d, a).items() if k != "request"}, indent=1)); sys.exit()
    cases = json.load(open(HERE / "sample_paths.json"))["cases"]
    for c in cases:
        if a.only and c["test"] not in a.only: continue
        if (out / c["test"] / "case.json").exists(): continue  # resume; never overwrite a finished case
        r = run_case(a.console, out, c["test"], c["dir"], a)
        print(c["test"], c["category"], r.get("status"), r.get("wall_seconds"), flush=True)
