"""One real-browser pass over the whole run-control flow on a Console that asks for the operator's password:
sign in, open a live Run, steer it, pause it, resume it, stop it, then open its result and its report.

The Run is STARTED through the API (starting a Run takes a registered environment and the saved model profile; this script does not
drive that form). Everything after that is the browser: typing into the Run's input box and clicking its buttons. Each step records what
the page showed and what the API said, separately.

    python tests/benchmark/run_browser_flow.py --out <dir> --password-file <file>
"""
import argparse
import base64
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright  # noqa: E402

from tests.benchmark import eval_target  # noqa: E402
from tests.benchmark.run_console_eval import request_body  # noqa: E402
from tests.benchmark.run_control_eval import Args, STEER  # noqa: E402

CONSOLE = "http://127.0.0.1:18091"


def make_call(password):
    token = "Basic " + base64.b64encode(f"operator:{password}".encode()).decode()

    def call(method, path, body=None, raw=False):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(CONSOLE + path, data=data, method=method,
                                         headers={"Content-Type": "application/json", "Authorization": token})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                content = response.read()
                return response.status, content if raw else json.loads(content or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode(errors="replace")[:500]
    return call


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--password-file", required=True)
    args = parser.parse_args()
    password = Path(args.password_file).read_text(encoding="utf-8").strip()
    call = make_call(password)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    record = {"steps": []}
    target = eval_target.Target()

    def step(name, **info):
        record["steps"].append({"step": name, "t": round(time.time() - record["t0"], 1), **info})
        print(name, json.dumps(info, ensure_ascii=False)[:300], flush=True)

    record["t0"] = time.time()
    try:
        # without the password nothing is served
        status_without = None
        try:
            urllib.request.urlopen(CONSOLE + "/api/runs", timeout=10)
            status_without = 200
        except urllib.error.HTTPError as exc:
            status_without = exc.code
        step("api: without password", http=status_without)
        code, created = call("POST", "/api/runs/batch", request_body(Args, f"http://127.0.0.1:{target.port}"))
        run_id = record["run_id"] = created["run_id"]
        step("api: run started", http=code, run_id=run_id)

        def waiting():
            control = call("GET", f"/api/runs/{run_id}/control")[1]
            return isinstance(control, dict) and control.get("pending")
        began = time.time()
        while time.time() - began < 120 and not waiting():
            time.sleep(1)

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            bad = browser.new_context(http_credentials={"username": "operator", "password": "wrong"})
            page = bad.new_page()
            response = page.goto(f"{CONSOLE}/runs/{run_id}/live")
            step("browser: wrong password", http=response.status if response else None)
            bad.close()
            context = browser.new_context(viewport={"width": 1400, "height": 1000},
                                          http_credentials={"username": "operator", "password": password})
            page = context.new_page()
            page.goto(f"{CONSOLE}/runs/{run_id}/live")
            page.wait_for_timeout(3000)
            page.screenshot(path=str(out / "1-live.png"))
            record["buttons_before"] = page.locator("button").evaluate_all(
                "els => els.map(e => ({text: (e.innerText||'').trim().slice(0,30), aria: e.getAttribute('aria-label'), title: e.title, disabled: e.disabled}))")
            step("browser: live page open", buttons=len(record["buttons_before"]))
            # Steer
            box = page.locator("textarea").last
            box.fill(STEER)
            box.press("Enter")
            began = time.time()
            applied = False
            while time.time() - began < 40 and not applied:
                page.wait_for_timeout(2000)
                applied = "반영되었습니다" in page.inner_text("body")
            page.screenshot(path=str(out / "2-steered.png"), full_page=True)
            instructions = call("GET", f"/api/runs/{run_id}/instructions")[1]
            step("browser: steer", page_shows_applied=applied, api_states=[i["state"] for i in instructions["instructions"]])
            record["buttons_after_steer"] = page.locator("button").evaluate_all(
                "els => els.map(e => ({text: (e.innerText||'').trim().slice(0,30), aria: e.getAttribute('aria-label'), title: e.title}))")
            # Pause
            clicked = None
            for label in ("일시정지", "일시 정지", "Pause", "정지"):
                candidate = page.get_by_role("button", name=label)
                if candidate.count():
                    candidate.first.click()
                    clicked = label
                    break
            page.wait_for_timeout(8000)
            api_state = call("GET", f"/api/runs/batch/{run_id}")[1]
            step("browser: pause", clicked=clicked, api_state=api_state.get("status") if isinstance(api_state, dict) else api_state)
            page.screenshot(path=str(out / "3-paused.png"), full_page=True)
            record["buttons_paused"] = page.locator("button").evaluate_all(
                "els => els.map(e => ({text: (e.innerText||'').trim().slice(0,30), aria: e.getAttribute('aria-label'), title: e.title}))")
            # Resume
            resumed = None
            for label in ("재개", "Resume", "다시 시작"):
                candidate = page.get_by_role("button", name=label)
                if candidate.count():
                    candidate.first.click()
                    resumed = label
                    break
            page.wait_for_timeout(8000)
            api_state = call("GET", f"/api/runs/batch/{run_id}")[1]
            step("browser: resume", clicked=resumed, api_state=api_state.get("status") if isinstance(api_state, dict) else api_state)
            page.screenshot(path=str(out / "4-resumed.png"), full_page=True)
            # Stop
            stopped = None
            for locator in (page.get_by_role("button", name="중단"), page.get_by_role("button", name="Stop"),
                            page.get_by_role("button", name="정지")):
                if locator.count():
                    locator.first.click()
                    stopped = "named button"
                    break
            page.wait_for_timeout(6000)
            api_state = call("GET", f"/api/runs/batch/{run_id}")[1]
            step("browser: stop", clicked=stopped, api_state=api_state.get("status") if isinstance(api_state, dict) else api_state)
            page.screenshot(path=str(out / "5-stopped.png"), full_page=True)
            # Result and report
            page.goto(f"{CONSOLE}/runs/{run_id}")
            page.wait_for_timeout(4000)
            page.screenshot(path=str(out / "6-result.png"), full_page=True)
            record["result_text"] = page.inner_text("body")[:1500]
            browser.close()
        code, document = call("GET", f"/api/runs/{run_id}/report/export.docx", raw=True)
        (out / "report.docx").write_bytes(document if code == 200 else b"")
        step("api: report", http=code, bytes=len(document) if code == 200 else 0)
        code, report = call("GET", f"/api/runs/{run_id}/report")
        step("api: report json", http=code, findings=len((report or {}).get("findings", [])) if isinstance(report, dict) else None)
        call("POST", f"/api/runs/batch/{run_id}/stop")
    finally:
        record["target"] = {"requests": [r["path"] for r in target.snapshot()["requests"]], "changes": [c["path"] for c in target.snapshot()["changes"]]}
        target.close()
    (out / "flow.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
