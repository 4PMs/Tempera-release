"""Docker E2E with MOCK model services. Not collected by pytest (no test_ prefix); run it by hand:

    python tests/e2e/docker_e2e.py [--workers 2] [--keep]

Console Run (real Console API in Docker) -> real Planner/Scheduler/Workers/ActionBoundary/ROE-RS filter -> Gateway Controller
-> verification -> report. The planner and the ROE-RS screener are scripted (tests/e2e/mock_services.py); nothing here says
anything about a real model.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.e2e import mock_services  # noqa: E402

PROJECT = "temperae2e"


def sh(*args, check=True, env=None):
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", env={**os.environ, **(env or {})})
    if check and result.returncode:
        raise SystemExit(f"{' '.join(args)} failed:\n{result.stdout}\n{result.stderr}")
    return result


def call(base, method, path, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--port", type=int, default=18090)
    parser.add_argument("--image", default=None)
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    # One reusable tag (built by scripts/docker-build.ps1) instead of a new e2e-<commit> tag per run.
    image = args.image or "tempera-console:eval"
    server = mock_services.serve()
    mock_port = server.server_address[1]
    compose = ["docker", "compose", "-p", PROJECT, "-f", "deployment/docker/compose.yaml", "-f", "tests/e2e/compose.e2e.yaml"]
    env = {"E2E_IMAGE": image, "E2E_PORT": str(args.port)}
    base = f"http://127.0.0.1:{args.port}"
    report = {"model_kind": "MOCK (scripted planner and screener; no real LLM)", "image": image, "workers": args.workers}
    try:
        sh(*compose, "up", "-d", "--no-build", env=env)
        for _ in range(60):
            health = [sh("docker", "inspect", f"{PROJECT}-{name}-1", "--format", "{{.State.Health.Status}}", check=False).stdout.strip()
                      for name in ("console", "gateway-controller")]
            if health == ["healthy", "healthy"]:
                break
            time.sleep(2)
        else:
            raise SystemExit(f"console and Gateway Controller did not both become healthy: {health}")
        report["image_id"] = sh("docker", "inspect", f"{PROJECT}-console-1", "--format", "{{.Image}}").stdout.strip()
        target = f"http://127.0.0.1:{mock_port}"
        # The same settings path a customer uses for a real key: the saved model profile, not a per-run key.
        code, saved = call(base, "POST", "/api/llm-providers", {
            "provider": "openai-compatible", "model": "mock-planner",
            "base_url": f"http://host.docker.internal:{mock_port}/v1", "api_key": "mock-key-not-a-secret"})
        report["provider_profile"] = {"http": code, "body": saved if code != 201 else "saved"}
        payload = {
            "model": "mock-planner", "target_url": target,
            "initial_instruction": "Map the approved fixture and check its metrics page.",
            "parallel_workers": args.workers, "approval_mode": "auto",
            "roe_rs_model": "mock-screener", "roe_rs_base_url": f"http://host.docker.internal:{mock_port}",
            "run_profile": "assessment", "timeout": 300,
        }
        status, started = call(base, "POST", "/api/runs/batch", payload)
        report["start"] = {"http": status, "body": started if status != 202 else {k: started.get(k) for k in ("run_id", "status")}}
        if status != 202:
            raise SystemExit(json.dumps(report, indent=2, default=str))
        run_id = started.get("run_id") or started.get("id")
        report["run_id"] = run_id
        deadline = time.time() + 240
        summary = {}
        while time.time() < deadline:
            _, summary = call(base, "GET", f"/api/runs/{run_id}")
            if isinstance(summary, dict) and summary.get("status") not in (None, "running", "queued", "starting", "created"):
                break
            time.sleep(3)
        report["final_status"] = summary.get("status") if isinstance(summary, dict) else summary
        report["termination"] = summary.get("termination") if isinstance(summary, dict) else None
        _, view = call(base, "GET", f"/api/runs/{run_id}/orchestration")
        report["orchestration"] = view
        _, report_payload = call(base, "GET", f"/api/runs/{run_id}/report")
        _, gateway = call(base, "GET", f"/api/runs/{run_id}/gateway-evidence")
        _, findings = call(base, "GET", f"/api/runs/{run_id}/findings")
        _, verification = call(base, "GET", f"/api/runs/{run_id}/finding-verification")
        _, artifact_catalog = call(base, "GET", f"/api/runs/{run_id}/artifacts")
        worker_artifact = next((item for item in (artifact_catalog if isinstance(artifact_catalog, list) else [])
                                if str(item.get("name", "")).endswith("/worker-results.json")), None)
        execution = None
        if worker_artifact:
            _, execution = call(base, "GET", f"/api/runs/{run_id}/artifacts/{worker_artifact['source']}/"
                                f"{worker_artifact['name'].split('/', 1)[1]}/download")
        report["contract_checks"] = {
            "report_persisted": isinstance(report_payload, dict) and report_payload.get("persisted") is True,
            "gateway_integrity": gateway.get("integrity") if isinstance(gateway, dict) else None,
            "gateway_reference_count": sum(1 for item in (view.get("observations") or [])
                                            if isinstance(item, dict) and item.get("action_id")),
            "finding_verification_available": isinstance(verification, dict),
            "unclassified_findings": len(((report_payload.get("derived") or {}).get("assessment") or {}).get("unclassified_findings") or [])
                                     if isinstance(report_payload, dict) else None,
            "execution_steps": execution.get("execution_steps") if isinstance(execution, dict) else None,
            "worker_artifact": worker_artifact.get("name") if worker_artifact else None,
            "execution_keys": sorted(execution) if isinstance(execution, dict) else None,
            "finding_counts": findings.get("counts") if isinstance(findings, dict) else None,
        }
        _, log = call(f"http://127.0.0.1:{mock_port}", "GET", "/__log")
        report["target_side_log"] = log
    finally:
        if not args.keep:
            sh(*compose, "down", "-v", check=False, env=env)
        server.shutdown()
    out = Path(os.environ.get("E2E_OUT", ROOT / "tests" / "artifacts" / "docker-e2e.json"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"wrote {out}")
    print(json.dumps({k: report[k] for k in ("model_kind", "image", "run_id", "final_status", "termination") if k in report}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
