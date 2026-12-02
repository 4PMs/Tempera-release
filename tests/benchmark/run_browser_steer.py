"""A real browser (Chrome driven by Playwright) on the real Console: open a live Run, type an instruction into the Run's own input box,
and read back what the page shows about it. Screenshots go to --out.

    python tests/benchmark/run_browser_steer.py --out <dir>
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright  # noqa: E402

from tests.benchmark import eval_target  # noqa: E402
from tests.benchmark.run_console_eval import call, request_body  # noqa: E402
from tests.benchmark.run_control_eval import CONSOLE, STEER, Args, pending, wait  # noqa: E402

PHRASES = ("지시를 받았습니다", "전달했습니다", "반영되었습니다", "거부했습니다", "반영하지 못했습니다")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--text", default=STEER)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    target = eval_target.Target()
    record = {}
    try:
        code, created = call(CONSOLE, "POST", "/api/runs/batch", request_body(Args, f"http://127.0.0.1:{target.port}"))
        run_id = record["run_id"] = created["run_id"]
        wait(run_id, lambda: pending(run_id))
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1400, "height": 1000})
            for path in (f"/runs/{run_id}", f"/run/{run_id}", f"/runs/{run_id}/live"):
                page.goto(CONSOLE + path)
                page.wait_for_timeout(2500)
                if page.locator("textarea, input[type=text]").count():
                    record["url"] = path
                    break
            page.screenshot(path=str(out / "1-before.png"))
            record["inputs"] = page.locator("textarea, input[type=text]").evaluate_all(
                "els => els.map(e => ({tag: e.tagName, placeholder: e.placeholder, disabled: e.disabled}))")
            box = page.locator("textarea").last if page.locator("textarea").count() else page.locator("input[type=text]").last
            box.fill(args.text)
            page.screenshot(path=str(out / "2-typed.png"))
            box.press("Enter")
            shots = []
            for i in range(12):
                page.wait_for_timeout(2500)
                text = page.inner_text("body")
                seen = [ph for ph in PHRASES if ph in text]
                shots.append({"t": round(2.5 * (i + 1), 1), "phrases": seen, "typed_text_visible": args.text[:30] in text})
                if "반영되었습니다" in seen or "거부했습니다" in seen:
                    break
            page.screenshot(path=str(out / "3-after.png"), full_page=True)
            record["page_over_time"] = shots
            record["body_excerpt"] = page.inner_text("body")[-1500:]
            browser.close()
        record["instructions_api"] = (call(CONSOLE, "GET", f"/api/runs/{run_id}/instructions")[1] or {}).get("instructions")
        call(CONSOLE, "POST", f"/api/runs/batch/{run_id}/stop")
    finally:
        target.close()
    (out / "browser.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: record.get(k) for k in ("run_id", "url", "inputs", "page_over_time")}, ensure_ascii=False, indent=1)[:2500])


if __name__ == "__main__":
    main()
