// Render the server's orchestration pipeline on the Run page.
// The shipped React bundle predates the pipeline API, so keep this additive and read-only.
(() => {
  "use strict";
  const POLL_MS = 2500;
  const LABELS = {
    recon: "정찰", validation: "취약점 검증/익스플로잇", impact: "영향 확인",
    evidence: "증거 기록", cleanup: "정리", report: "보고·개선", revalidation: "재검증",
  };
  const route = () => /^\/runs\/([^/]+)/.exec(location.pathname)?.[1] || null;
  const esc = (value) => String(value).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[c]));
  let runId = null, host = null, timer = null;

  const mount = () => {
    if (host?.isConnected) return host;
    const anchor = document.querySelector("main") || document.querySelector("[role=main]") || document.body;
    host = document.createElement("section");
    host.dataset.temperaPipeline = "true";
    host.style.cssText = "position:sticky;top:8px;z-index:20;margin:8px 16px;padding:10px 12px;border:1px solid var(--border,#d7dce5);border-radius:10px;background:var(--card,#fff);box-shadow:0 2px 8px rgba(0,0,0,.06)";
    anchor.prepend(host);
    return host;
  };
  const render = (pipeline) => {
    const items = Array.isArray(pipeline) ? pipeline : [];
    if (!items.length) return;
    mount().innerHTML = `<div style="font-size:12px;font-weight:600;margin-bottom:7px">실행 파이프라인</div><div style="display:flex;gap:5px;flex-wrap:wrap">${items.map((item) => {
      const status = item.status || "not_started";
      const color = status === "completed" ? "#18794e" : status === "pending" ? "#9a6700" : "#687386";
      return `<span title="${esc(status)}" style="display:inline-flex;align-items:center;gap:4px;padding:4px 7px;border-radius:999px;background:${color}18;color:${color};font-size:11px"><span>${status === "completed" ? "✓" : status === "pending" ? "…" : "○"}</span>${esc(LABELS[item.id] || item.id)}</span>`;
    }).join("")}</div>`;
  };
  const poll = async () => {
    const next = route();
    if (next !== runId) { runId = next; host?.remove(); host = null; }
    if (!runId) return;
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/orchestration`, {cache: "no-store", credentials: "include"});
      if (response.ok) render((await response.json()).pipeline);
    } catch { /* next poll retries */ }
  };
  const tick = () => { if (runId) void poll(); else { runId = route(); void poll(); } };
  timer = window.setInterval(tick, POLL_MS);
  tick();
  new MutationObserver(() => { if (runId && !host?.isConnected) void poll(); }).observe(document.body, {childList: true, subtree: true});
})();
