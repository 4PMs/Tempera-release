// Presentation-safe mobile Run viewer. It displays only an opaque capture
// reference produced by the emulator-only Playwright bridge; it never lists
// devices, reads a phone directly, or renders raw event payloads.
(() => {
  "use strict";
  const PANEL_ID = "tempera-mobile-run-visualization";
  const POLL_MS = 1500;
  let runId = null;
  let cursor = 0;
  let capture = null;
  let shownCaptureId = null;

  const currentRun = () => (/^\/runs\/([^/]+)\/live\/?$/.exec(location.pathname) || [])[1] || null;
  const safe = (value) => /^emulator-[a-f0-9]{16}$/.test(value || "") ? value : null;
  const label = (phase) => phase === "live_preview" ? "실시간 미리보기 · 최신 프레임" : phase === "app_foreground" ? "승인된 앱 실행 화면" : "모바일 화면";
  const time = (value) => {
    const parsed = new Date(value || 0);
    return Number.isNaN(parsed.getTime()) ? "방금" : parsed.toLocaleTimeString();
  };

  const mount = () => {
    const main = document.querySelector("main");
    const feed = document.querySelector('section[aria-label="진행"]');
    const host = main || feed;
    if (!host) return null;
    let panel = document.getElementById(PANEL_ID);
    if (!panel) {
      panel = document.createElement("section");
      panel.id = PANEL_ID;
      panel.style.cssText = "margin:12px 16px 0;padding:12px;border:1px solid var(--border);border-radius:10px;background:var(--card)";
      host.insertBefore(panel, host.firstChild);
    }
    return panel;
  };

  const pending = (panel, message) => {
    if (panel.dataset.mode === "pending") return;
    panel.dataset.mode = "pending";
    panel.innerHTML = `<div style="font-size:13px;font-weight:600">에뮬레이터 화면</div><p style="margin:6px 0 0;font-size:12px;color:var(--muted-foreground)">${message}</p>`;
  };

  const ensureViewer = (panel) => {
    if (panel.dataset.mode === "viewer") return;
    panel.dataset.mode = "viewer";
    panel.innerHTML = `<div style="display:flex;justify-content:space-between;gap:8px;align-items:center"><strong style="font-size:13px">에뮬레이터 화면</strong><span data-mobile-phase style="font-size:11px;color:var(--muted-foreground)"></span></div><img data-mobile-image alt="승인된 에뮬레이터 실행 화면" style="display:block;max-width:100%;max-height:360px;margin-top:10px;border-radius:8px;border:1px solid var(--border);object-fit:contain;background:#111" /><p data-mobile-updated style="margin:8px 0 0;font-size:11px;color:var(--muted-foreground)"></p><p style="margin:4px 0 0;font-size:11px;color:var(--muted-foreground)">개인 기기 화면은 이 경로에서 수집하지 않습니다.</p>`;
  };

  const render = () => {
    const panel = mount();
    if (!panel) return;
    if (!capture) { pending(panel, "승인된 모바일 Run의 화면 캡처를 기다리는 중입니다."); return; }
    const id = safe(capture.capture_id);
    if (!id) { pending(panel, "화면 캡처를 사용할 수 없습니다. Run 결과는 계속 기록됩니다."); return; }
    ensureViewer(panel);
    panel.querySelector("[data-mobile-phase]").textContent = label(capture.phase);
    panel.querySelector("[data-mobile-updated]").textContent = `최근 프레임 수신 · ${time(capture.timestamp)}`;
    // Do not replace the whole panel on every poll. It reloads an identical
    // image repeatedly and makes the detail page visibly flicker.
    if (id !== shownCaptureId) {
      panel.querySelector("[data-mobile-image]").src = `/api/runs/${encodeURIComponent(runId)}/mobile-media/${encodeURIComponent(id)}.png?t=${encodeURIComponent(capture.timestamp || Date.now())}`;
      shownCaptureId = id;
    }
  };

  const poll = async () => {
    const next = currentRun();
    if (next !== runId) { runId = next; cursor = 0; capture = null; shownCaptureId = null; }
    if (!runId) return;
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/agent-events?cursor=${cursor}&limit=200`, { cache: "no-store" });
      if (response.ok) {
        const body = await response.json();
        for (const row of Array.isArray(body.records) ? body.records : []) {
          const event = row.record || {};
          if (event.event === "mobile_screen_capture") capture = event.status === "captured" && safe(event.capture_id) ? event : { status: event.status };
        }
        if (typeof body.cursor === "number") cursor = body.cursor;
      }
    } catch { /* Retried on the next refresh. */ }
    render();
  };

  // Rendering this panel changes the DOM. A body-wide MutationObserver would
  // repeatedly re-render it, so bounded polling is deliberately used instead.
  setInterval(poll, POLL_MS);
  poll();
})();
