// Adds the ARTEX-style report view to the existing Run detail tabs.
// It reuses the Console report API; it does not create a second report page.
(() => {
  "use strict";
  const POLL_MS = 2000;
  let runId = null;
  let panel = null;
  let reportTab = null;
  let active = false;
  let loading = false;
  let lastStatus = "";

  const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
  const route = () => {
    const match = /^\/runs\/([^/]+)\/live\/?$/.exec(location.pathname);
    return match ? decodeURIComponent(match[1]) : null;
  };
  const text = (value) => Array.isArray(value) ? value.join("\n") : String(value ?? "");
  const korean = (payload) => payload?.language === "ko" || /[가-힣]/.test(document.documentElement.lang || "") || /[가-힣]/.test(document.body.innerText.slice(0, 2000));
  const labels = (ko) => ko ? {
    report: "보고서", title: "침투 테스트 보고서", copy: "복사", copied: "복사됨",
    generated: "생성 시각", summary: "요약", findings: "취약점", scope: "범위",
    noFindings: "확인된 취약점이 없습니다.", waiting: "모든 Agent 작업이 끝나면 보고서가 생성됩니다.",
    loading: "보고서를 불러오는 중입니다.", error: "보고서를 불러오지 못했습니다.",
    severity: "심각도", evidence: "증거", recommendation: "권고 사항", confirmed: "확인됨",
  } : {
    report: "Report", title: "Penetration test report", copy: "Copy", copied: "Copied",
    generated: "Generated", summary: "Summary", findings: "Findings", scope: "Scope",
    noFindings: "No confirmed findings.", waiting: "The report will be generated when all Agents finish.",
    loading: "Loading report…", error: "Could not load the report.", severity: "Severity",
    evidence: "Evidence", recommendation: "Recommendation", confirmed: "Confirmed",
  };
  const severity = (row) => row.severity || row.cvss_score || "—";
  const render = (payload) => {
    if (!panel) return;
    const ko = korean(payload);
    const l = labels(ko);
    const doc = payload?.doc || {};
    const rows = Array.isArray(payload?.findings) ? payload.findings : [];
    const findings = rows.length ? rows.map((row, index) => {
      const cwe = row.cwe?.id ? `${row.cwe.id}${row.cwe.name ? ` · ${row.cwe.name}` : ""}` : "";
      const title = row.title || cwe || (ko ? `취약점 ${index + 1}` : `Finding ${index + 1}`);
      const body = [row.description, row.impact, row.short_recommendation].filter(Boolean).map(escape).join("<br>");
      const refs = Array.isArray(row.evidence_refs) ? row.evidence_refs : [];
      return `<article class="rounded-lg border border-border bg-background p-4"><div class="flex flex-wrap items-center justify-between gap-2"><h3 class="m-0 text-sm font-semibold">${escape(title)}</h3><span class="rounded-md bg-secondary px-2 py-1 text-xs">${escape(severity(row))}</span></div>${cwe ? `<p class="mt-2 mb-0 text-xs text-muted-foreground">${escape(cwe)}</p>` : ""}${body ? `<p class="mt-3 mb-0 whitespace-pre-wrap text-sm leading-6">${body}</p>` : ""}${refs.length ? `<div class="mt-3 text-xs text-muted-foreground"><strong>${escape(l.evidence)}:</strong> ${escape(refs.join(", "))}</div>` : ""}${row.recommendation ? `<div class="mt-3 text-sm"><strong>${escape(l.recommendation)}</strong><div class="mt-1 whitespace-pre-wrap text-muted-foreground">${escape(text(row.recommendation))}</div></div>` : ""}</article>`;
    }).join("") : `<p class="m-0 text-sm text-muted-foreground">${escape(l.noFindings)}</p>`;
    const scope = Array.isArray(doc.scope?.targets) ? doc.scope.targets : [];
    panel.innerHTML = `<div class="flex items-center justify-between gap-3 border-b border-border pb-3"><div><h2 class="m-0 text-base font-semibold">${escape(doc.title || l.title)}</h2><p class="mt-1 mb-0 text-xs text-muted-foreground">${escape(l.generated)}: ${escape(doc.report_date || "—")}</p></div><button type="button" data-copy-report class="inline-flex h-8 items-center rounded-md border border-input bg-background px-3 text-xs font-medium">${escape(l.copy)}</button></div><div class="mt-4 grid gap-4"><section><h3 class="mb-2 text-sm font-semibold">${escape(l.summary)}</h3><p class="m-0 whitespace-pre-wrap text-sm leading-6 text-muted-foreground">${escape(doc.executive_summary || "")}</p></section><section><h3 class="mb-2 text-sm font-semibold">${escape(l.scope)}</h3><p class="m-0 text-sm text-muted-foreground">${escape(scope.join(", ") || "—")}</p></section><section><h3 class="mb-2 text-sm font-semibold">${escape(l.findings)}</h3><div class="grid gap-3">${findings}</div></section></div>`;
    panel.querySelector("[data-copy-report]")?.addEventListener("click", async (event) => {
      const button = event.currentTarget;
      try { await navigator.clipboard.writeText(markdown(payload, ko)); button.textContent = l.copied; setTimeout(() => { button.textContent = l.copy; }, 1200); } catch { /* clipboard is optional */ }
    });
  };
  const markdown = (payload, ko) => {
    const l = labels(ko), doc = payload?.doc || {}, rows = payload?.findings || [];
    return [`# ${doc.title || l.title}`, `${l.generated}: ${doc.report_date || "—"}`, `\n## ${l.summary}\n${doc.executive_summary || ""}`, `\n## ${l.scope}\n${(doc.scope?.targets || []).join(", ") || "—"}`, `\n## ${l.findings}`, ...rows.map((row, i) => `\n### ${i + 1}. ${row.title || "Finding"}\n${row.cwe?.id || ""}\n${row.description || row.impact || ""}\n${row.recommendation || ""}`)].join("\n");
  };
  const hideNativePanels = (hide) => document.querySelectorAll('[role="tabpanel"]').forEach((el) => { if (el !== panel) el.hidden = hide; });
  const fetchReport = async () => {
    if (!runId || loading || !active) return;
    loading = true;
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/report`, { cache: "no-store", credentials: "include" });
      if (response.ok) { lastStatus = "ok"; render(await response.json()); }
      else if (panel && lastStatus !== "waiting") { lastStatus = "waiting"; panel.innerHTML = `<p class="m-0 text-sm text-muted-foreground">${escape(labels(true).waiting)}</p>`; }
    } catch { if (panel) panel.innerHTML = `<p class="m-0 text-sm text-destructive">${escape(labels(true).error)}</p>`; }
    loading = false;
  };
  const nativeTabs = () => [...document.querySelectorAll('button[role="tab"], a[role="tab"], button')].filter((el) => /브라우저|분류|아티팩트|로그|browser|findings|artifacts|logs/i.test((el.textContent || "").trim()));
  const mount = () => {
    const tabs = nativeTabs();
    const anchor = tabs[0];
    if (!anchor) return;
    const tabList = anchor.closest('[role="tablist"]') || anchor.parentElement;
    if (!tabList) return;
    if (!reportTab?.isConnected) {
      reportTab = document.createElement("button");
      reportTab.type = "button";
      reportTab.setAttribute("role", "tab");
      reportTab.className = anchor.className;
      reportTab.textContent = "보고서";
      tabList.appendChild(reportTab);
      reportTab.addEventListener("click", () => { active = true; reportTab.setAttribute("aria-selected", "true"); hideNativePanels(true); panel.hidden = false; fetchReport(); });
      tabs.forEach((tab) => tab.addEventListener("click", () => { active = false; hideNativePanels(false); if (panel) panel.hidden = true; reportTab?.setAttribute("aria-selected", "false"); }));
    }
    if (!panel?.isConnected) {
      panel = document.createElement("section");
      panel.className = "mt-3 rounded-xl border border-border bg-background p-5 shadow-sm";
      panel.hidden = true;
      const host = tabList.parentElement || tabList;
      host.appendChild(panel);
    }
  };
  const tick = () => { const next = route(); if (next !== runId) { runId = next; reportTab = null; panel = null; active = false; lastStatus = ""; } if (runId) { mount(); void fetchReport(); } };
  setInterval(tick, POLL_MS);
  new MutationObserver(tick).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", tick);
  tick();
})();
