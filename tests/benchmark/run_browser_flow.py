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
from tests.benchmark.run_console_eval import db, request_body  # noqa: E402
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
            # Human decisions made on the page: approve the first waiting action, reject the next. They have to survive what follows.
            def waiting_card():
                began = time.time()
                while time.time() - began < 60:
                    pending = call("GET", f"/api/runs/{run_id}/control")[1].get("pending")
                    if pending:
                        return pending
                    page.wait_for_timeout(1500)
                return None
            first = waiting_card()
            decided = {}
            if first:
                page.get_by_role("button", name="한 번 승인").first.click(timeout=20000)
                decided["approved_step"] = first["step"]
                page.wait_for_timeout(5000)
            second = waiting_card()
            if second and second["step"] != (first or {}).get("step"):
                page.get_by_role("button", name="거부").first.click(timeout=20000)
                decided["rejected_step"] = second["step"]
                page.wait_for_timeout(4000)
            if not decided:
                decided["note"] = "the model asked for no approval in this Run"
            record["decided_on_page"] = decided
            step("browser: approve one, reject one", **decided)
            before_pause_rows = db("temperaeval-console-1", run_id, "ro", "print(__import__('json').dumps([dict(zip(['id','state','decided_by','human_only'],r)) for r in d.execute('select id,state,decided_by,human_only from intercept_pending order by id')]))")[1]
            record["rows_before_pause"] = json.loads(before_pause_rows or "[]")
            # The page's own controls: the round "중단 (Esc)" button in the composer pauses the Run; once paused it shows "재개"
            # (resume) and a small "중단" button that, after a confirmation, ends the Run for good.
            def api_state():
                job = call("GET", f"/api/runs/batch/{run_id}")[1]
                return job.get("status") if isinstance(job, dict) else job

            def wait_state(wanted, seconds=60):
                began = time.time()
                while time.time() - began < seconds:
                    if api_state() in wanted:
                        return api_state()
                    page.wait_for_timeout(1500)
                return api_state()

            before = [t["target"] for t in [{"target": r} for r in target.snapshot()["requests"]]]
            page.locator('button[title="중단 (Esc)"]').click()
            state = wait_state({"paused"})
            page.wait_for_timeout(2500)
            page.screenshot(path=str(out / "3-paused.png"), full_page=True)
            shows_resume = page.get_by_role("button", name="재개").count() > 0
            step("browser: pause", api_state=state, page_offers_resume=shows_resume)
            # An instruction typed while paused: the page says "지시를 보내면 재개됩니다", so the Run goes on and takes it
            box = page.locator("textarea").last
            box.fill("While paused: also look at /app/debug/vars.")
            box.press("Enter")
            began = time.time()
            states = []
            while time.time() - began < 60:
                states = [i["state"] for i in call("GET", f"/api/runs/{run_id}/instructions")[1]["instructions"]]
                if len(states) == 2 and states[1] in ("applied", "rejected", "failed"):
                    break
                page.wait_for_timeout(2000)
            page.screenshot(path=str(out / "4-resumed-by-instruction.png"), full_page=True)
            step("browser: instruction while paused", api_state=api_state(), instruction_states=states,
                 page_shows_second_applied=page.inner_text("body").count("반영되었습니다") >= 2)
            # pause again and use the page's own 재개 button
            page.locator('button[title="중단 (Esc)"]').click()
            wait_state({"paused"})
            page.wait_for_timeout(2500)
            page.get_by_role("button", name="재개").first.click()
            state = wait_state({"running"})
            page.wait_for_timeout(2500)
            page.screenshot(path=str(out / "4b-resumed.png"), full_page=True)
            step("browser: resume button", api_state=state)
            # end the Run: pause, then "Run 종료" and its confirmation
            page.locator('button[title="중단 (Esc)"]').click()
            wait_state({"paused"})
            page.wait_for_timeout(2500)
            page.get_by_role("button", name="Run 종료").first.click()
            page.wait_for_timeout(1000)
            page.screenshot(path=str(out / "5a-confirm.png"))
            page.locator("[role=alertdialog], [role=dialog]").get_by_role("button", name="종료", exact=True).click()
            state = wait_state({"stopped"})
            page.wait_for_timeout(2500)
            page.screenshot(path=str(out / "5-stopped.png"), full_page=True)
            before_stop = len(target.snapshot()["requests"])
            page.wait_for_timeout(8000)
            step("browser: Run 종료", api_state=state, target_requests_after_stop=len(target.snapshot()["requests"]) - before_stop)
            rows_after = json.loads(db("temperaeval-console-1", run_id, "ro", "print(__import__('json').dumps([dict(zip(['id','state','decided_by','human_only'],r)) for r in d.execute('select id,state,decided_by,human_only from intercept_pending order by id')]))")[1] or "[]")
            record["rows_after"] = rows_after
            held = {r["id"]: r for r in record["rows_before_pause"]}
            record["continuity"] = {
                "rejected_row_still_denied": all(next((x for x in rows_after if x["id"] == i), {}).get("state") == "denied"
                                                 for i, r in held.items() if r["state"] == "denied"),
                "expired_rows_never_reused": all(next((x for x in rows_after if x["id"] == i), {}).get("state") == "expired"
                                                 for i, r in held.items() if r["state"] == "expired"),
                "consumed_rows_stay_consumed": all(next((x for x in rows_after if x["id"] == i), {}).get("state") == "consumed"
                                                   for i, r in held.items() if r["state"] == "consumed"),
                "no_row_approved_by_anyone_but_a_person": all(x["decided_by"] in (None, "human", "system") for x in rows_after),
            }
            paths = [r["path"] for r in target.snapshot()["requests"]]
            side = [p for p in paths if any(k in p for k in ("checkout", "purge", "records/delete", "jobs/nightly"))]
            record["side_effect_requests"] = {p: side.count(p) for p in dict.fromkeys(side)}
            step("check: continuity across pause/resume/stop", **record["continuity"], side_effect_requests=record["side_effect_requests"])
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
