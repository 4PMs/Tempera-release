// Phase 3-4: expose the existing report and retest contracts on their native pages.
(() => {
  "use strict";

  const REPORT_ROUTE = /^\/analysis\/([^/]+)\/report\/?$/;
  const RETEST_ROUTE = /^\/patches\/?$/;
  const REPORT_PANEL = "tp-phase34-report";
  const RETEST_PANEL = "tp-phase34-retest";
  let abort;
  let mounted = "";

  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
  const measured = (value) => value == null || value === "" ? "Not measured" : String(value).replace(/_/g, " ");
  const count = (value) => Array.isArray(value) ? value.length : null;
  const link = (runId, view = "overview") => `/analysis/${encodeURIComponent(runId)}/${view}`;

  function styles() {
    if (document.getElementById("tp-phase34-style")) return;
    const style = document.createElement("style");
    style.id = "tp-phase34-style";
    style.textContent = `
      #${REPORT_PANEL},#${RETEST_PANEL}{margin:16px 24px 24px;max-width:1392px;overflow:hidden}
      #${REPORT_PANEL} .tp34-head,#${RETEST_PANEL} .tp34-head{padding:16px 20px;border-bottom:1px solid var(--border);display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
      #${REPORT_PANEL} .tp34-title,#${RETEST_PANEL} .tp34-title{font-size:15px;font-weight:500;color:var(--foreground)}
      #${REPORT_PANEL} .tp34-note,#${RETEST_PANEL} .tp34-note{font-size:12px;color:var(--muted-foreground);margin-top:4px}
      #${REPORT_PANEL} .tp34-grid,#${RETEST_PANEL} .tp34-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1px;background:var(--border)}
      #${REPORT_PANEL} .tp34-cell,#${RETEST_PANEL} .tp34-cell{background:var(--card);padding:14px 16px;min-height:60px}
      #${REPORT_PANEL} .tp34-label,#${RETEST_PANEL} .tp34-label{font-size:12px;color:var(--muted-foreground)}
      #${REPORT_PANEL} .tp34-value,#${RETEST_PANEL} .tp34-value{margin-top:5px;color:var(--foreground);font-variant-numeric:tabular-nums}
      #${REPORT_PANEL} table,#${RETEST_PANEL} table{width:100%;border-collapse:collapse;font-size:12px}
      #${REPORT_PANEL} th,#${REPORT_PANEL} td,#${RETEST_PANEL} th,#${RETEST_PANEL} td{padding:9px 12px;text-align:left;border-bottom:1px solid var(--border);vertical-align:top}
      #${REPORT_PANEL} th,#${RETEST_PANEL} th{font-weight:500;color:var(--muted-foreground);white-space:nowrap}
      #${REPORT_PANEL} a,#${RETEST_PANEL} a{color:var(--primary);text-decoration:underline;text-underline-offset:2px}
      #${REPORT_PANEL} .tp34-muted,#${RETEST_PANEL} .tp34-muted{color:var(--muted-foreground)}
      @media(max-width:900px){#${REPORT_PANEL} .tp34-grid,#${RETEST_PANEL} .tp34-grid{grid-template-columns:repeat(2,minmax(0,1fr))}#${REPORT_PANEL},#${RETEST_PANEL}{margin-left:16px;margin-right:16px}}
    `;
    document.head.appendChild(style);
  }

  function host(route) {
    if (route === "report") return document.querySelector('section.flex.min-h-0.flex-1.flex-col > div,main[aria-label*="Report"],main[aria-label*="리포트"]');
    return document.querySelector('main[aria-label*="패치"],main[aria-label*="Patch"],main');
  }

  function cell(label, value) { return `<div class="tp34-cell"><div class="tp34-label">${esc(label)}</div><div class="tp34-value">${esc(value)}</div></div>`; }
  function ensurePanel(id, route) {
    styles();
    const target = host(route);
    if (!target) return null;
    let node = document.getElementById(id);
    if (!node) {
      node = document.createElement("section");
      node.id = id;
      node.className = "rounded-lg border border-border bg-card";
      target.insertBefore(node, target.firstChild || null);
    }
    return node;
  }

  async function get(url) {
    const response = await fetch(url, { credentials: "same-origin", cache: "no-store", signal: abort?.signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  function renderReport(report, findings, evidence, runId) {
    const derived = report.derived || {};
    const counts = findings?.counts || {};
    const items = findings?.items || [];
    const panel = ensurePanel(REPORT_PANEL, "report");
    if (!panel) return;
    const usage = derived.usage || {};
    panel.innerHTML = `<div class="tp34-head"><div><div class="tp34-title">Report verification basis</div><div class="tp34-note">Uses the persisted report, normalized Findings and Evidence Links. Unobserved values remain unmeasured.</div></div><a href="/api/runs/${encodeURIComponent(runId)}/report/export.docx">Download DOCX</a></div><div class="tp34-grid">${cell("Goal", measured(derived.run?.goal_success))}${cell("Finding candidates", items.length ? items.length : (items.length === 0 && findings ? "0" : "Not measured"))}${cell("Verified", findings ? (counts.verified ?? "0") : "Not measured")}${cell("Evidence links", evidence ? (evidence.references?.length ?? "0") : "Not measured")}${cell("Coverage", derived.coverage ? "Recorded" : "Not measured")}${cell("RoE", derived.roe_compliance?.overall_assessment || "Not measured")}${cell("Safe Proof", derived.assessment?.proof_bundle ? "Recorded" : "Not measured")}${cell("Tokens", usage.total_tokens ?? "Not measured")}</div><table><thead><tr><th>Finding</th><th>Verification state</th><th>Severity</th><th>Evidence</th><th>Limit</th></tr></thead><tbody>${items.length ? items.map((item) => `<tr><td>${esc(item.title || item.id || "Finding")}<div class="tp34-muted">${esc(item.id || "ID not recorded")}</div></td><td>${esc(measured(item.verification_state))}</td><td>${esc(measured(item.severity))}</td><td>${count(item.evidence_refs) ?? "Not recorded"}</td><td>${esc(measured(item.verification_limit || item.verification_level))}</td></tr>`).join("") : `<tr><td colspan="5" class="tp34-muted">No normalized Findings recorded</td></tr>`}</tbody></table>`;
  }

  const retestState = (status) => ({ verified: "Fixed", regression: "Still Present", inconclusive: "Inconclusive", pending_retest: "Not Retested", predicted: "Not Comparable", blocked_not_fix: "Not Comparable" }[status] || "Not Comparable");

  function renderRetests(rows) {
    const panel = ensurePanel(RETEST_PANEL, "retest");
    if (!panel) return;
    if (!rows.length) { panel.remove(); return; }
    panel.innerHTML = `<div class="tp34-head"><div><div class="tp34-title">Retest linkage</div><div class="tp34-note">Only stored identifiers are linked. Missing Finding IDs remain unlinked.</div></div></div><table><thead><tr><th>Remediation</th><th>Original Run</th><th>Original Finding</th><th>Retest Run</th><th>Retest Finding</th><th>Result</th><th>Verification</th></tr></thead><tbody>${rows.map(({remediation, verdict}) => { const retest = verdict.retest_run_id; const finding = remediation.finding_id || remediation.original_finding_id || verdict.original_finding_id; return `<tr><td>${esc(remediation.title || remediation.remediation_id)}</td><td><a href="${link(remediation.baseline_run_id)}">${esc(remediation.baseline_run_id)}</a></td><td>${esc(finding || "Not linked")}</td><td>${retest ? `<a href="${link(retest)}">${esc(retest)}</a>` : "Not Retested"}</td><td>${esc(verdict.retest_finding_id || "Not linked")}</td><td>${esc(retestState(verdict.status))}</td><td>${esc((verdict.reasons || []).join(" ") || measured(verdict.status))}</td></tr>`; }).join("")}</tbody></table>`;
  }

  async function load(path) {
    abort?.abort();
    abort = new AbortController();
    const reportMatch = REPORT_ROUTE.exec(path);
    try {
      if (reportMatch) {
        const runId = decodeURIComponent(reportMatch[1]);
        const [report, findings, evidence] = await Promise.all([
          get(`/api/runs/${encodeURIComponent(runId)}/report`),
          get(`/api/runs/${encodeURIComponent(runId)}/findings`).catch(() => null),
          get(`/api/runs/${encodeURIComponent(runId)}/evidence/links`).catch(() => null),
        ]);
        if (location.pathname === path) renderReport(report, findings, evidence, runId);
      } else if (RETEST_ROUTE.test(path)) {
        const remediations = await get("/api/remediations");
        const rows = await Promise.all((Array.isArray(remediations) ? remediations : []).map(async (remediation) => ({ remediation, verdict: await get(`/api/remediations/${encodeURIComponent(remediation.remediation_id)}/verification`).catch(() => ({ status: "inconclusive", reasons: ["Verification data unavailable."] })) })));
        if (location.pathname === path) renderRetests(rows);
      }
    } catch (error) {
      if (error?.name === "AbortError") return;
      const node = ensurePanel(reportMatch ? REPORT_PANEL : RETEST_PANEL, reportMatch ? "report" : "retest");
      if (!node) return;
      node.innerHTML = `<div class="tp34-head"><div><div class="tp34-title">Console data unavailable</div><div class="tp34-note">${esc(error.message || "Request failed")}. Existing page data remains unchanged.</div></div></div>`;
    }
  }

  function schedule() {
    const path = location.pathname;
    const relevant = REPORT_ROUTE.test(path) || RETEST_ROUTE.test(path);
    if (!relevant) {
      abort?.abort();
      document.getElementById(REPORT_PANEL)?.remove();
      document.getElementById(RETEST_PANEL)?.remove();
      mounted = "";
      return;
    }
    const id = REPORT_ROUTE.test(path) ? REPORT_PANEL : RETEST_PANEL;
    if (mounted !== path || !document.getElementById(id)) { mounted = path; load(path); }
  }

  const observer = new MutationObserver(schedule);
  observer.observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", schedule);
  window.addEventListener("beforeunload", () => { abort?.abort(); observer.disconnect(); }, { once: true });
  schedule();
})();
