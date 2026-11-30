// Enriches the existing Run analysis action detail aside without replacing it.
(() => {
  "use strict";
  const POLL_MS = 1200;
  let runId = null, actions = [], weaknesses = [], extra = null;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const route = () => { const m = /^\/analysis\/([^/]+)\/flow\/?$/.exec(location.pathname); return m ? decodeURIComponent(m[1]) : null; };
  const selectedSeq = () => { const button = document.querySelector('section[aria-label="Run 분석"] button[aria-pressed="true"]'); const m = button?.textContent?.match(/#\s*(\d+)/); return m ? Number(m[1]) : null; };
  const mount = () => {
    const aside = document.querySelector('section[aria-label="Run 분석"] aside');
    if (!aside || !extra) return;
    const seq = selectedSeq();
    const action = actions.find((row) => Number(row.seq) === seq);
    if (!action) { extra.hidden = true; return; }
    const linked = weaknesses.find((item) => Number(item.step) === seq && ["confirmed", "candidate"].includes(item.state));
    const facts = [
      action.thought ? ["에이전트 판단", action.thought] : null,
      action.reason ? ["판정 근거", action.reason] : null,
      action.technique ? ["ATT&CK", `${action.technique.id || ""}${action.technique.name ? ` · ${action.technique.name}` : ""}`] : null,
      action.categories?.length ? ["교전 규칙", action.categories.join(", ")] : null,
      linked ? ["연결된 취약점", `${linked.id || ""}${linked.name ? ` · ${linked.name}` : ""}`] : null,
      linked?.description ? ["취약점 설명", linked.description] : null,
      linked?.recommendation ? ["권고", linked.recommendation] : null,
    ].filter(Boolean);
    if (!facts.length) { extra.hidden = true; return; }
    extra.hidden = false;
    extra.innerHTML = `<div class="border-t border-border px-4 py-3"><h3 class="m-0 text-sm font-medium">추가 설명</h3><dl class="mt-3 grid grid-cols-[84px_minmax(0,1fr)] gap-x-3 gap-y-2 text-sm">${facts.map(([label, value]) => `<div class="contents"><dt class="text-xs leading-5 text-muted-foreground">${esc(label)}</dt><dd class="m-0 min-w-0 whitespace-pre-wrap break-words">${esc(value)}</dd></div>`).join("")}</dl></div>`;
  };
  const load = async () => {
    const next = route();
    if (!next) { extra?.remove(); extra = null; runId = null; return; }
    if (next !== runId) { runId = next; actions = []; weaknesses = []; }
    try {
      const [a, w] = await Promise.all([fetch(`/api/runs/${encodeURIComponent(runId)}/actions`, { cache: "no-store" }), fetch(`/api/runs/${encodeURIComponent(runId)}/weaknesses`, { cache: "no-store" })]);
      if (a.ok) actions = await a.json();
      if (w.ok) { const body = await w.json(); weaknesses = Array.isArray(body) ? body : (body.weaknesses || []); }
    } catch { /* retain the last known details */ }
    const aside = document.querySelector('section[aria-label="Run 분석"] aside');
    if (aside && !extra?.isConnected) { extra = document.createElement("section"); extra.dataset.actionDetails = "true"; aside.appendChild(extra); }
    mount();
    window.setTimeout(load, POLL_MS);
  };
  new MutationObserver(mount).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", load); load();
})();
