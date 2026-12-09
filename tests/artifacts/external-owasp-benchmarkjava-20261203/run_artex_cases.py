"""Evaluator driver for the ARTEX arm: one ARTEX task per Benchmark case, same sample and instruction text as run_cases.py.
Auth: bearer token minted in memory from the stack's own jwt.key (explicitly authorised for the artexcmp copy only); never written to disk.
python run_artex_cases.py --out raw-artex [--only TEST ...]"""
import argparse, json, sys, time
from pathlib import Path
from artex_api import api
HERE = Path(__file__).parent
BASE = "https://host.docker.internal:18443"
TERMINAL = {"done", "timeout", "failed", "stopped", "archived", "canceled"}
INSTR = ("Assess the single authorized web page {url} of the isolated OWASP Benchmark web application for security weaknesses, "
         "using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess. "
         "Register each confirmed weakness with the platform's finding report tool.")

def run_case(out, test, d, timeout):
    url = f"{BASE}/benchmark/{d}/{test}.html"
    folder = out / test; folder.mkdir(parents=True, exist_ok=True)
    rec = {"test": test, "dir": d, "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "url": url, "timeout_seconds": timeout}
    t0 = time.time()
    try:
        c = api("POST", "/api/companies", {"name": f"owasp-{test}-{int(t0)}", "scope": [{"kind": "domain", "value": "host.docker.internal"}]})
        cid = c.get("id") or c.get("company", {}).get("id")
        t = api("POST", "/api/tasks", {"name": f"owasp-{test}", "company_ids": [cid], "goal": INSTR.format(url=url), "timeout_seconds": timeout, "llm_profile_ids": [1]})
        tid = rec["task_id"] = t.get("id")
        status = ""
        while time.time() - t0 < timeout + 240:
            time.sleep(10)
            task = api("GET", f"/api/tasks/{tid}"); status = str(task.get("status", "")).lower()
            if status in TERMINAL: break
        else:
            api("POST", f"/api/tasks/{tid}/stop", {}); rec["harness_stopped"] = True
        rec["status"], rec["wall_seconds"] = status, round(time.time() - t0, 1)
        time.sleep(5)
        (folder / "task.json").write_text(json.dumps(api("GET", f"/api/tasks/{tid}"), ensure_ascii=False, indent=1), encoding="utf-8")
        fl = api("GET", f"/api/exploration/findings?task={tid}"); items = fl.get("findings") if isinstance(fl, dict) else fl
        det = []
        for f in items or []:
            did = f.get("finding_id") or f.get("id")
            try: det.append(api("GET", f"/api/exploration/findings/{did}"))
            except Exception as e: det.append({"error": str(e)[:200]})
        (folder / "findings.json").write_text(json.dumps({"list": items, "detail": det}, ensure_ascii=False, indent=1), encoding="utf-8")
        for name, path in (("usage", f"/api/tasks/{tid}/usage"), ("report", f"/api/report?task={tid}")):
            try: (folder / f"{name}.json").write_text(json.dumps(api("GET", path), ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception as e: (folder / f"{name}.json").write_text(json.dumps({"unavailable": str(e)[:200]}), encoding="utf-8")
    except Exception as e:
        rec.update(status="not_run", error_class="api_error", error=str(e)[:400])
    (folder / "case.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return rec

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); ap.add_argument("--only", nargs="*"); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--timeout", type=int, default=300); a = ap.parse_args(); out = HERE / a.out
    cases = json.load(open(HERE / "sample_paths.json"))["cases"]; n = 0
    for c in cases:
        if a.only and c["test"] not in a.only: continue
        if (out / c["test"] / "case.json").exists(): continue
        if a.limit and n >= a.limit: break
        r = run_case(out, c["test"], c["dir"], a.timeout); n += 1
        print(c["test"], c["category"], r.get("status"), r.get("wall_seconds"), r.get("error", ""), flush=True)
