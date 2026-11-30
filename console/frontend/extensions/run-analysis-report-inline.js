// Adds the report to the existing Run detail right-side tab group.
// It intentionally does not create a new page or a separate report view.
(() => {
  "use strict";
  const POLL_MS = 2000;
  let runId = null, tab = null, panel = null, tabList = null, host = null, active = false;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const route = () => { const m = /^\/runs\/([^/]+)\/live\/?$/.exec(location.pathname); return m ? decodeURIComponent(m[1]) : null; };
  const reportTab = () => [...document.querySelectorAll('button[role="tab"],a[role="tab"]')].find((el) => /\uBD84\uB958|classification|findings/i.test(el.textContent || ""));
  const reportHost = (button) => button?.closest('[role="tablist"]')?.parentElement || button?.parentElement?.parentElement;
  const render = (payload) => {
    if (!panel) return;
    const doc = payload?.doc || {};
    const rows = Array.isArray(payload?.findings) ? payload.findings : [];
    const cards = rows.length ? rows.map((row, index) => {
      const cwe = row.cwe?.id ? `${row.cwe.id}${row.cwe.name ? ` · ${row.cwe.name}` : ""}` : "";
      const title = row.title || cwe || `Finding ${index + 1}`;
      const body = row.description || row.impact || row.short_recommendation || "";
      return `<article class="border-b border-border px-4 py-3 last:border-b-0"><div class="flex items-start justify-between gap-3"><div class="min-w-0"><h3 class="m-0 break-words text-sm font-medium">${esc(title)}</h3>${cwe ? `<p class="mt-1 mb-0 text-xs text-muted-foreground">${esc(cwe)}</p>` : ""}</div><span class="shrink-0 rounded-md bg-secondary px-2 py-1 text-xs">${esc(row.severity || row.cvss_score || "—")}</span></div>${body ? `<p class="mt-2 mb-0 whitespace-pre-wrap break-words text-sm text-muted-foreground">${esc(body)}</p>` : ""}</article>`;
    }).join("") : `<p class="m-0 px-4 py-8 text-center text-sm text-muted-foreground">\uD655\uC778\uB41C \uCDE8\uC57D\uC810\uC774 \uC5C6\uC2B5\uB2C8\uB2E4.</p>`;
    panel.innerHTML = `<div class="border-b border-border px-4 py-3"><h2 class="m-0 text-sm font-semibold">${esc(doc.title || "Penetration test report")}</h2><p class="mt-1 mb-0 text-xs text-muted-foreground">${esc(doc.executive_summary || payload?.status || "")}</p></div><div>${cards}</div>`;
  };
  const load = async () => {
    if (!active || !runId || !panel) return;
    try { const res = await fetch(`/api/runs/${encodeURIComponent(runId)}/report`, { cache: "no-store", credentials: "include" }); if (res.ok) render(await res.json()); } catch { /* keep the existing panel */ }
  };
  const showNative = () => { if (panel) panel.hidden = true; active = false; tab?.setAttribute("aria-selected", "false"); };
  const showReport = () => { if (!host || !panel) return; host.querySelectorAll('[role="tabpanel"]').forEach((el) => { if (el !== panel) el.hidden = true; }); panel.hidden = false; active = true; tab?.setAttribute("aria-selected", "true"); void load(); };
  const mount = () => {
    const anchor = reportTab();
    if (!anchor) return;
    tabList = anchor.closest('[role="tablist"]') || anchor.parentElement;
    host = reportHost(anchor);
    if (!tabList || !host) return;
    if (!tab?.isConnected) {
      tab = document.createElement("button");
      tab.type = "button"; tab.setAttribute("role", "tab"); tab.className = anchor.className;
      tab.textContent = "\uBCF4\uACE0\uC11C"; tab.dataset.inlineReport = "true";
      tabList.appendChild(tab); tab.addEventListener("click", showReport);
      tabList.querySelectorAll('[role="tab"]:not([data-inline-report])').forEach((el) => el.addEventListener("click", showNative));
    }
    if (!panel?.isConnected) {
      panel = document.createElement("div"); panel.setAttribute("role", "tabpanel"); panel.dataset.inlineReportPanel = "true";
      panel.className = "min-h-0 overflow-y-auto"; panel.hidden = true; host.appendChild(panel);
    }
  };
  const tick = () => { const next = route(); if (next !== runId) { tab?.remove(); panel?.remove(); runId = next; tab = null; panel = null; active = false; } if (runId) mount(); if (active) void load(); setTimeout(tick, POLL_MS); };
  new MutationObserver(mount).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", tick); tick();
})();
