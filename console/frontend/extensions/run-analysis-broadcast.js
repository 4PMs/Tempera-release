// Connects the existing Run analysis core-path view to the persisted ARTEX-style
// broadcast feed. This is an inline panel, not a second page or a second Run view.
(() => {
  "use strict";
  const POLL_MS = 2000;
  const labels = { goal: "Goal", intent: "Intent", fact: "Fact", vulnerability: "Vulnerability", hint: "Hint", digest: "Digest" };
  let runId = null, panel = null, timer = 0, filter = "all", newestFirst = true, enabled = false;
  const escape = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const route = () => { const m = /^\/analysis\/([^/]+)(?:\/([^/]+))?\/?$/.exec(location.pathname); return m ? { id: decodeURIComponent(m[1]), view: m[2] || "overview" } : null; };
  const time = (v) => { const d = new Date(v); return Number.isFinite(d.getTime()) ? d.toLocaleTimeString("ko-KR") : ""; };
  const mount = () => {
    const host = document.querySelector('section[aria-label="Run 분석"]');
    if (!host) return;
    if (panel?.isConnected) return;
    panel = document.createElement("section");
    panel.className = "mx-4 my-3 rounded-lg border border-border bg-card md:mx-6";
    const content = host.children[1] || host;
    content.prepend(panel);
  };
  const render = (body) => {
    if (!panel) return;
    const rows = (body.records || []).filter((row) => filter === "all" || row.category === filter);
    const ordered = newestFirst ? [...rows].reverse() : rows;
    const chips = ["all", ...Object.keys(labels)].map((key) => `<button type="button" data-broadcast-filter="${key}" class="inline-flex h-7 items-center rounded-md px-2 text-xs ${filter === key ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"}">${key === "all" ? "전체" : labels[key]}</button>`).join("");
    const items = ordered.length ? ordered.map((row) => `<article class="grid grid-cols-[auto_minmax(0,1fr)] gap-3 border-t border-border px-3 py-3 first:border-t-0"><div class="pt-0.5 text-right text-xs tabular-nums text-muted-foreground">${escape(time(row.timestamp))}</div><div class="min-w-0"><div class="flex flex-wrap items-center gap-2 text-xs"><span class="rounded-md bg-secondary px-2 py-0.5 font-medium">${escape(labels[row.category] || row.category)}</span><span class="font-medium text-foreground">${escape(row.agent)}</span>${row.status ? `<span class="text-muted-foreground">${escape(row.status)}</span>` : ""}</div><p class="mt-1 mb-0 break-words text-sm text-foreground">${escape(row.title && row.title !== row.category ? row.title : row.content)}</p>${row.title && row.title !== row.category && row.content !== row.title ? `<p class="mt-1 mb-0 break-words text-xs text-muted-foreground">${escape(row.content)}</p>` : ""}</div></article>`).join("") : `<p class="m-0 px-3 py-4 text-sm text-muted-foreground">아직 Broadcast 기록이 없습니다.</p>`;
    panel.innerHTML = `<div class="flex flex-wrap items-center gap-2 px-3 py-2"><h2 class="m-0 mr-2 text-sm font-semibold">Broadcast · 핵심 경로</h2><div class="flex flex-wrap items-center gap-0.5 rounded-lg bg-secondary p-0.5">${chips}</div><button type="button" data-broadcast-order class="ml-auto inline-flex h-7 items-center rounded-md border border-input px-2 text-xs">${newestFirst ? "최신순" : "오래된순"}</button><span class="text-xs text-muted-foreground">${rows.length}건</span></div><div class="max-h-[520px] overflow-y-auto">${items}</div>`;
    panel.querySelectorAll("[data-broadcast-filter]").forEach((button) => button.addEventListener("click", () => { filter = button.dataset.broadcastFilter; render(body); }));
    panel.querySelector("[data-broadcast-order]")?.addEventListener("click", () => { newestFirst = !newestFirst; render(body); });
  };
  const poll = async () => {
    if (!runId || !enabled || !panel) return;
    try { const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/broadcast?limit=500`, { cache: "no-store", credentials: "include" }); if (response.ok) render(await response.json()); } catch { /* keep the last feed visible */ }
  };
  const tick = () => {
    const next = route();
    if (!next) { panel?.remove(); panel = null; runId = null; enabled = false; return; }
    if (next.id !== runId) { panel?.remove(); panel = null; runId = next.id; filter = "all"; newestFirst = true; }
    enabled = next.view === "flow" || !!document.querySelector('button[aria-label*="공격 흐름"], a[aria-label*="공격 흐름"]');
    if (enabled) { mount(); void poll(); }
    clearTimeout(timer); timer = window.setTimeout(tick, POLL_MS);
  };
  new MutationObserver(tick).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", tick);
  tick();
})();
