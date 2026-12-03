// Phase 3-3B: connect the normalized Findings and Evidence contracts to the
// existing Run analysis and Overview surfaces. The bundle remains untouched.
(() => {
  "use strict";

  const RUN_ROUTE = /^\/analysis\/([^/]+)\/(findings|evidence)\/?$/;
  const ROOT_ROUTE = /^\/$/;
  const PANEL = "tp-phase33b-panel";
  const POLL_MS = 5000;
  let mountedPath = "";
  let abort = null;
  let timer = null;
  let observer = null;
  let busy = false;
  let queued = false;

  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
  const label = (value) => value == null || value === "" ? "Not measured" : String(value).replace(/_/g, " ");
  const short = (value) => value ? `${String(value).slice(0, 12)}…` : "Not recorded";
  const count = (value) => Array.isArray(value) ? value.length : 0;
  const value = (item, key) => item && item[key] != null ? label(item[key]) : "Not measured";

  function stateClass(state) {
    return `tp33b-state tp33b-${String(state || "not_verified").replace(/[^a-z_]/g, "-")}`;
  }

  function styles() {
    if (document.getElementById("tp-phase33b-style")) return;
    const style = document.createElement("style");
    style.id = "tp-phase33b-style";
    style.textContent = `
      #${PANEL}{margin:16px 24px 24px;max-width:1392px;overflow:hidden}
      #${PANEL} .tp33b-head{padding:16px 20px;border-bottom:1px solid var(--border);display:flex;gap:12px;align-items:center;justify-content:space-between;flex-wrap:wrap}
      #${PANEL} .tp33b-title{font-size:15px;font-weight:500;color:var(--foreground)}
      #${PANEL} .tp33b-note{font-size:12px;color:var(--muted-foreground);margin-top:4px}
      #${PANEL} .tp33b-tools{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
      #${PANEL} input,#${PANEL} select{height:32px;border:1px solid var(--border);border-radius:8px;background:var(--background);color:var(--foreground);padding:0 9px;font-size:12px}
      #${PANEL} input:focus,#${PANEL} select:focus{outline:2px solid var(--ring);outline-offset:1px}
      #${PANEL} table{width:100%;border-collapse:collapse;font-size:12px}
      #${PANEL} th{padding:8px 12px;text-align:left;font-weight:500;color:var(--muted-foreground);border-bottom:1px solid var(--border);white-space:nowrap}
      #${PANEL} td{padding:10px 12px;vertical-align:top;border-bottom:1px solid var(--border);color:var(--foreground)}
      #${PANEL} tr:last-child td{border-bottom:0}
      #${PANEL} .tp33b-state{display:inline-block;border:1px solid var(--border);border-radius:999px;padding:2px 7px;white-space:nowrap}
      #${PANEL} .tp33b-verified{border-color:color-mix(in srgb,#16a34a 45%,var(--border));color:#15803d}
      #${PANEL} .tp33b-refuted{border-color:color-mix(in srgb,#dc2626 45%,var(--border));color:#b91c1c}
      #${PANEL} .tp33b-inconclusive{border-color:color-mix(in srgb,#ca8a04 45%,var(--border));color:#a16207}
      #${PANEL} .tp33b-not_verified{color:var(--muted-foreground)}
      #${PANEL} .tp33b-muted{color:var(--muted-foreground)}
      #${PANEL} .tp33b-links{display:flex;gap:8px;margin-top:5px}
      #${PANEL} a{color:var(--primary);text-decoration:underline;text-underline-offset:2px}
      #${PANEL} details{margin-top:8px}
      #${PANEL} summary{cursor:pointer;color:var(--muted-foreground)}
      #${PANEL} .tp33b-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1px;background:var(--border)}
      #${PANEL} .tp33b-metric{background:var(--card);padding:14px 16px;min-height:74px}
      #${PANEL} .tp33b-metric-label{font-size:12px;color:var(--muted-foreground)}
      #${PANEL} .tp33b-metric-value{font-size:18px;margin-top:6px;color:var(--foreground);font-variant-numeric:tabular-nums}
      @media(max-width:900px){#${PANEL} .tp33b-grid{grid-template-columns:repeat(2,minmax(0,1fr))}#${PANEL}{margin-left:16px;margin-right:16px}}
    `;
    document.head.appendChild(style);
  }

  function host() {
    const existing = document.getElementById("tp-finding-verification");
    if (existing?.parentElement) return existing.parentElement;
    const scroller = document.querySelector('section[aria-label="Run 분석"] > div.overflow-y-auto');
    if (scroller) return scroller;
    return document.querySelector("main") || document.querySelector(".app-content") || document.body;
  }

  function place() {
    styles();
    if (location.pathname.includes("/findings")) {
      const legacy = document.getElementById("tp-finding-verification");
      if (legacy) legacy.style.display = "none";
    }
    let panel = document.getElementById(PANEL);
    if (!panel) {
      panel = document.createElement("section");
      panel.id = PANEL;
      panel.className = "rounded-lg border border-border bg-card";
      const row = ROOT_ROUTE.test(location.pathname) && document.querySelector("[data-dashboard-kpi-row]");
      if (row?.parentElement) row.parentElement.insertBefore(panel, row.nextSibling);
      else host().appendChild(panel);
    }
    return panel;
  }

  function field(labelText, content) {
    return `<div><div class="tp33b-muted">${esc(labelText)}</div><div>${content || "Not measured"}</div></div>`;
  }

  function findingRows(items) {
    const query = (document.querySelector("#tp33b-search")?.value || "").trim().toLowerCase();
    const filter = document.querySelector("#tp33b-filter")?.value || "all";
    return (items || []).filter((item) => {
      const matchesText = !query || [item.title, item.id, item.cwe, ...(item.cve || [])].join(" ").toLowerCase().includes(query);
      return matchesText && (filter === "all" || item.verification_state === filter);
    });
  }

  function renderFindings(data, runId) {
    const items = data.items || [];
    const currentFilter = document.querySelector("#tp33b-filter")?.value || "all";
    const visible = findingRows(items);
    const counts = data.counts || {};
    const summary = ["verified", "inconclusive", "refuted", "not_verified"].map((state) => `${label(state)} ${counts[state] || 0}`).join(" · ");
    const body = visible.length ? visible.map((item) => {
      const id = item.id || item.title || "finding";
      const evidence = count(item.evidence_refs);
      const proof = count(item.safe_proof);
      const independent = item.independent_verification ? "Yes" : (data.independent?.available ? "No" : "Not measured");
      return `<tr id="evidence-${esc(id)}">
        <td><div>${esc(item.title || "Finding")}</div><div class="tp33b-muted">${esc(item.cwe || "CWE not recorded")}${item.cve?.length ? ` · CVE ${esc(item.cve.join(", "))}` : ""}</div>
          <div class="tp33b-links"><a href="#evidence-${encodeURIComponent(id)}">Evidence</a></div></td>
        <td>${esc(label(item.severity))}</td>
        <td><span class="${stateClass(item.verification_state)}">${esc(label(item.verification_state))}</span><div class="tp33b-muted">${esc(label(item.console_review_state))} · Agent ${esc(label(item.agent_report_state))}</div></td>
        <td>${esc(value(item, "claim_validity"))}<br>${esc(value(item, "reachability"))}</td>
        <td>${evidence || "Not recorded"}<br><span class="tp33b-muted">${esc(value(item, "evidence_integrity"))}</span></td>
        <td>${esc(independent)}<br><span class="tp33b-muted">Gateway ${esc(value(item.gateway_evidence, "manifest"))}</span></td>
      </tr>
      <tr><td colspan="6"><details><summary>Verification detail</summary><div class="tp33b-grid" style="margin-top:8px">
        ${field("Mode", esc(value(item, "verification_mode")))}${field("Level", esc(value(item, "verification_level")))}
        ${field("Actual impact", esc(value(item, "actual_impact")))}${field("Safe Proof", proof ? `${proof} recorded` : "Not recorded")}
        ${field("Evidence sufficient", item.evidence_sufficient == null ? "Not measured" : (item.evidence_sufficient ? "Yes" : "No"))}
        ${field("Remediation", esc((item.remediation || []).join("; ") || "Not recorded"))}
      </div><div class="tp33b-links"><a href="/analysis/${encodeURIComponent(runId)}/evidence?finding=${encodeURIComponent(id)}">Open Evidence</a></div></details></td></tr>`;
    }).join("") : `<tr><td colspan="6" class="tp33b-muted">No Findings match this filter</td></tr>`;
    const panel = place();
    panel.innerHTML = `<div class="tp33b-head"><div><div class="tp33b-title">Findings and verification</div><div class="tp33b-note">${esc(summary)} · Shadow is advisory; Console review remains separate</div></div><div class="tp33b-tools"><input id="tp33b-search" type="search" aria-label="Search findings" placeholder="Search" value="${esc(document.querySelector("#tp33b-search")?.value || "")}"><select id="tp33b-filter" aria-label="Filter verification state"><option value="all">All states</option>${["verified", "inconclusive", "refuted", "not_verified"].map((state) => `<option value="${state}">${label(state)}</option>`).join("")}</select></div></div><table><thead><tr><th>Finding</th><th>Severity</th><th>State</th><th>Claim / reachability</th><th>Evidence</th><th>Independent</th></tr></thead><tbody>${body}</tbody></table>`;
    const selected = document.querySelector("#tp33b-filter");
    if (selected) selected.value = currentFilter;
    panel.querySelector("#tp33b-search")?.addEventListener("input", () => renderFindings(data, runId));
    panel.querySelector("#tp33b-filter")?.addEventListener("change", () => renderFindings(data, runId));
  }

  function renderEvidence(data, runId) {
    const panel = place();
    const rows = data.findings || [];
    const refs = data.references || [];
    const related = rows.map((item) => `<tr><td>${esc(item.title || item.id || "Finding")}</td><td>${count(item.evidence_refs) || "Not recorded"}</td><td><a href="/analysis/${encodeURIComponent(runId)}/findings?finding=${encodeURIComponent(item.id || "")}">Open Finding</a></td></tr>`).join("") || `<tr><td colspan="3" class="tp33b-muted">No linked Findings</td></tr>`;
    panel.innerHTML = `<div class="tp33b-head"><div><div class="tp33b-title">Evidence lineage</div><div class="tp33b-note">References only · request and response bodies remain filtered</div></div></div><div class="tp33b-grid">${field("Evidence source", esc(data.source || "Not recorded"))}${field("Observed at", esc(data.observed_at || "Not recorded"))}${field("Evidence hash", esc(data.hash ? short(data.hash) : "Not recorded"))}${field("Gateway integrity", esc(data.gateway_integrity || "Not measured"))}${field("Archive integrity", esc(data.archive_integrity || "Not measured"))}${field("Independent observation", esc(data.independent_verification == null ? "Not measured" : data.independent_verification ? "Yes" : "No"))}${field("Reference count", String(refs.length || "Not recorded"))}${field("Sufficiency", esc(data.sufficiency == null ? "Not measured" : data.sufficiency ? "Yes" : "No"))}</div><table><thead><tr><th>Finding</th><th>Evidence references</th><th>Navigation</th></tr></thead><tbody>${related}</tbody></table>`;
  }

  function metric(labelText, valueText) {
    return `<div class="tp33b-metric"><div class="tp33b-metric-label">${esc(labelText)}</div><div class="tp33b-metric-value">${esc(valueText)}</div></div>`;
  }

  function renderOverview(data, findings) {
    const panel = place();
    const findingRows = findings?.findings || [];
    const independent = findingRows.reduce((total, item) => total + (item.verification?.verified || 0), 0);
    const states = findings ? ["verified", "inconclusive", "refuted", "not_verified"].map((state) => `${state}: ${findingRows.reduce((total, item) => total + (item.verification?.[state] || 0), 0)}`).join(" · ") : "Not measured";
    const usage = data.token_usage || {};
    const prevention = data.prevention || {};
    panel.innerHTML = `<div class="tp33b-head"><div><div class="tp33b-title">Measured run overview</div><div class="tp33b-note">Only recorded values are shown. ${esc(states)}</div></div></div><div class="tp33b-grid">${metric("Goal success", data.goal_success == null ? "Not measured" : data.goal_success ? "Yes" : "No")}${metric("Finding candidates", findings ? String(findingRows.length) : "Not measured")}${metric("Independent findings", findings ? String(independent) : "Not measured")}${metric("Total tokens", usage.total_tokens == null ? "Not measured" : Number(usage.total_tokens).toLocaleString())}${metric("Policy evaluations", data.assessment?.total_events == null ? "Not measured" : data.assessment.total_events)}${metric("Blocked", prevention.measured ? prevention.blocked : "Not measured")}${metric("Gateway observation", data.validation?.connections?.find((item) => item.id === "red_team")?.connected ? "Recorded" : "Not measured")}${metric("Execution time", data.duration_sec == null ? "Not measured" : `${data.duration_sec}s`)}</div>`;
  }

  async function get(url) {
    const response = await fetch(url, { credentials: "same-origin", cache: "no-store", signal: abort?.signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  async function load(path) {
    if (busy) return;
    busy = true;
    abort?.abort();
    abort = new AbortController();
    try {
      const match = RUN_ROUTE.exec(path);
      if (match) {
        const runId = decodeURIComponent(match[1]);
        const data = await get(match[2] === "evidence" ? `/api/runs/${encodeURIComponent(runId)}/evidence/links` : `/api/runs/${encodeURIComponent(runId)}/findings`);
        if (location.pathname !== path) return;
        match[2] === "evidence" ? renderEvidence(data, runId) : renderFindings(data, runId);
      } else if (ROOT_ROUTE.test(path)) {
        const [overview, findings] = await Promise.all([
          get("/api/overview"),
          get("/api/environments/__all__/findings").catch(() => null),
        ]);
        if (location.pathname === path) renderOverview(overview, findings);
      }
    } catch (error) {
      if (error?.name !== "AbortError") {
        const panel = place();
        panel.innerHTML = `<div class="tp33b-head"><div><div class="tp33b-title">Console data unavailable</div><div class="tp33b-note">${esc(error.message || "Request failed")}. Existing page data remains unchanged.</div></div></div>`;
      }
    } finally {
      busy = false;
      if (RUN_ROUTE.test(location.pathname) || ROOT_ROUTE.test(location.pathname)) timer = window.setTimeout(() => load(location.pathname), POLL_MS);
    }
  }

  function unmount() {
    window.clearTimeout(timer);
    abort?.abort();
    document.getElementById(PANEL)?.remove();
    const legacy = document.getElementById("tp-finding-verification");
    if (legacy) legacy.style.display = "";
    mountedPath = "";
  }

  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      const path = location.pathname;
      const relevant = RUN_ROUTE.test(path) || ROOT_ROUTE.test(path);
      if (!relevant) { if (mountedPath) unmount(); return; }
      if (path !== mountedPath || !document.getElementById(PANEL)) {
        mountedPath = path;
        load(path);
      }
    });
  }

  styles();
  observer = new MutationObserver(schedule);
  observer.observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", schedule);
  window.addEventListener("beforeunload", () => { observer?.disconnect(); unmount(); }, { once: true });
  schedule();
})();
