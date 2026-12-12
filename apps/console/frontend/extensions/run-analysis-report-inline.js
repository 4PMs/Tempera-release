// Adds the report to the existing Run detail right-side tab group.
// It intentionally does not create a new page or a separate report view.
(() => {
  "use strict";
  const POLL_MS = 2000;
  let runId = null, tab = null, panel = null, tabList = null, host = null, active = false;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const route = () => { const m = /^\/runs\/([^/]+)\/live\/?$/.exec(location.pathname); return m ? decodeURIComponent(m[1]) : null; };
  const reportTab = () => [...document.querySelectorAll('button[role="tab"],a[role="tab"]')].find((el) => /\uBD84\uB958|classification|findings/i.test(el.textContent || ""));
  const reportHost = (button) => {
    const nativePanelId = button?.getAttribute("aria-controls");
    const nativePanel = nativePanelId ? document.getElementById(nativePanelId) : null;
    return nativePanel?.parentElement || button?.closest('[role="tablist"]')?.parentElement;
  };
  const assessmentOf = (payload) => payload?.derived?.assessment || payload?.customer_sources?.run?.assessment || {};
  const reportState = (payload) => {
    if (payload?.persisted === true) {
      const revision = Number.isInteger(payload.revision) ? ` v${payload.revision}` : "";
      return `\uC800\uC7A5\uB428${revision}`;
    }
    return "\uC2E4\uC2DC\uAC04 \uC0DD\uC131\uBCF8";
  };
  const render = (payload) => {
    if (!panel) return;
    const doc = payload?.doc || {};
    const conclusion = assessmentOf(payload).conclusion;
    const emptyMessage = conclusion === "no_finding"
      ? "\uD655\uC778\uB41C \uCDE8\uC57D\uC810\uC774 \uC5C6\uC2B5\uB2C8\uB2E4."
      : conclusion === "blocked"
        ? "\uC815\uCC45 \uCC28\uB2E8\uC73C\uB85C \uCDE8\uC57D\uC810 \uC5EC\uBD80\uB97C \uD655\uC815\uD560 \uC218 \uC5C6\uC2B5\uB2C8\uB2E4."
        : conclusion === "inconclusive"
          ? "\uC99D\uC801 \uBD80\uC871\uC73C\uB85C \uCDE8\uC57D\uC810 \uC5EC\uBD80\uB97C \uD655\uC815\uD560 \uC218 \uC5C6\uC2B5\uB2C8\uB2E4."
          : "\uCDE8\uC57D\uC810 \uD310\uC815 \uACB0\uACFC\uAC00 \uC544\uC9C1 \uC5C6\uC2B5\uB2C8\uB2E4.";
    const rows = Array.isArray(payload?.findings) ? payload.findings : [];
    const cards = rows.length ? rows.map((row, index) => {
      const cwe = row.cwe?.id ? `${row.cwe.id}${row.cwe.name ? ` · ${row.cwe.name}` : ""}` : "";
      const title = row.title || cwe || `Finding ${index + 1}`;
      const body = row.description || row.impact || row.short_recommendation || "";
      return `<article class="border-b border-border px-4 py-3 last:border-b-0"><div class="flex items-start justify-between gap-3"><div class="min-w-0"><h3 class="m-0 break-words text-sm font-medium">${esc(title)}</h3>${cwe ? `<p class="mt-1 mb-0 text-xs text-muted-foreground">${esc(cwe)}</p>` : ""}</div><span class="shrink-0 rounded-md bg-secondary px-2 py-1 text-xs">${esc(row.severity || row.cvss_score || "—")}</span></div>${body ? `<p class="mt-2 mb-0 whitespace-pre-wrap break-words text-sm text-muted-foreground">${esc(body)}</p>` : ""}</article>`;
    }).join("") : `<p class="m-0 px-4 py-8 text-center text-sm text-muted-foreground">${emptyMessage}</p>`;
    panel.innerHTML = `<div class="border-b border-border px-4 py-3"><h2 class="m-0 text-sm font-semibold">${esc(doc.title || "Penetration test report")}</h2><p class="mt-1 mb-0 whitespace-pre-wrap text-xs text-muted-foreground">${esc(doc.executive_summary || payload?.status || "")}</p><p class="mt-1 mb-0 text-xs text-muted-foreground">${esc(reportState(payload))}</p></div><div>${cards}</div>`;
  };
  const load = async () => {
    if (!active || !runId || !panel) return;
    const requestedRunId = runId;
    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(requestedRunId)}/report`, { cache: "no-store", credentials: "include" });
      if (!res.ok) throw new Error(`보고서를 불러오지 못했습니다. (HTTP ${res.status})`);
      const payload = await res.json();
      if (active && runId === requestedRunId && panel?.isConnected) render(payload);
    } catch (error) {
      if (active && runId === requestedRunId && panel?.isConnected) {
        panel.innerHTML = `<p role="alert" class="m-0 px-4 py-6 text-sm text-destructive">${esc(error?.message || "보고서를 불러오지 못했습니다.")}</p>`;
      }
    }
  };
  const showNative = () => {
    if (panel) { panel.hidden = true; panel.setAttribute("data-state", "inactive"); }
    active = false;
    tab?.setAttribute("aria-selected", "false");
    tab?.setAttribute("data-state", "inactive");
  };
  const showReport = (event) => {
    event?.preventDefault();
    event?.stopPropagation();
    if (!host || !panel) return;
    tabList?.querySelectorAll('[role="tab"]').forEach((el) => {
      el.setAttribute("aria-selected", el === tab ? "true" : "false");
      el.setAttribute("data-state", el === tab ? "active" : "inactive");
      if (el !== tab) el.tabIndex = -1;
    });
    host.querySelectorAll('[role="tabpanel"]').forEach((el) => { if (el !== panel) { el.hidden = true; el.setAttribute("data-state", "inactive"); } });
    panel.setAttribute("data-state", "active");
    panel.hidden = false;
    active = true;
    void load();
  };
  const mount = () => {
    const anchor = reportTab();
    if (!anchor) return;
    tabList = anchor.closest('[role="tablist"]') || anchor.parentElement;
    host = reportHost(anchor);
    if (!tabList || !host) return;
    if (!tab?.isConnected) {
      tab = document.createElement("button");
      tab.type = "button"; tab.setAttribute("role", "tab"); tab.setAttribute("aria-selected", "false"); tab.tabIndex = -1; tab.className = anchor.className;
      tab.textContent = "\uBCF4\uACE0\uC11C"; tab.dataset.inlineReport = "true";
      tab.id = `inline-report-tab-${runId}`;
      tab.setAttribute("aria-controls", `inline-report-panel-${runId}`);
      tabList.appendChild(tab); tab.addEventListener("click", showReport, true);
    }
    tabList.querySelectorAll('[role="tab"]:not([data-inline-report])').forEach((el) => {
      if (el.dataset.inlineReportBound) return;
      el.dataset.inlineReportBound = "true";
      el.addEventListener("click", showNative, true);
    });
    if (!panel?.isConnected) {
      panel = document.createElement("div"); panel.setAttribute("role", "tabpanel"); panel.dataset.inlineReportPanel = "true";
      panel.id = `inline-report-panel-${runId}`;
      panel.setAttribute("aria-labelledby", `inline-report-tab-${runId}`);
      const nativePanel = document.getElementById(anchor.getAttribute("aria-controls"));
      panel.className = nativePanel?.className || "flex-1 outline-none";
      panel.tabIndex = 0; panel.hidden = true; host.appendChild(panel);
    } else if (panel.parentElement !== host) host.appendChild(panel);
  };
  const tick = () => { const next = route(); if (next !== runId) { tab?.remove(); panel?.remove(); runId = next; tab = null; panel = null; active = false; } if (runId) mount(); if (active) void load(); setTimeout(tick, POLL_MS); };
  new MutationObserver(mount).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", tick); tick();
})();
