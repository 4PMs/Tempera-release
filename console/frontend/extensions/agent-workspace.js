// ARTEX-style live Agent workspace inside the existing Run detail screen.
(() => {
  "use strict";

  const POLL_MS = 1200;
  const labels = {
    auto: "Auto",
    "penetration-testing": "Penetration Testing",
    "report-writer": "Report writer",
    "vulnerability-best": "Vulnerability Best",
  };
  const state = { runId: null, events: [], selected: "all", busy: false };

  const escape = (value) => String(value ?? "").replace(/[&<>\"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));

  const css = `
    .tp-agent-workspace{margin:12px 16px 0;border:1px solid var(--border);border-radius:12px;background:var(--card);color:var(--foreground);overflow:hidden;box-shadow:0 1px 2px rgba(0,0,0,.03)}
    .tp-agent-workspace *{box-sizing:border-box}
    .tp-agent-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 16px;border-bottom:1px solid var(--border)}
    .tp-agent-title{font-size:15px;font-weight:600}.tp-agent-meta{color:var(--muted-foreground);font-size:12px}
    .tp-agent-kpis{display:flex;flex-wrap:wrap;gap:6px}.tp-agent-kpi{padding:4px 8px;border-radius:999px;background:var(--secondary);font-size:12px}.tp-agent-kpi.risk{background:color-mix(in oklab,var(--destructive) 12%,var(--card));color:var(--destructive)}
    .tp-agent-body{display:grid;grid-template-columns:190px minmax(0,1fr);min-height:220px}
    .tp-agent-list{padding:8px;border-right:1px solid var(--border);background:color-mix(in oklab,var(--secondary) 35%,var(--card))}
    .tp-agent-tab{display:flex;width:100%;align-items:center;justify-content:space-between;gap:8px;padding:9px 10px;border:0;border-radius:8px;background:transparent;color:var(--foreground);font:inherit;font-size:13px;text-align:left;cursor:pointer}
    .tp-agent-tab:hover{background:var(--accent)}.tp-agent-tab.active{background:var(--background);box-shadow:0 1px 2px rgba(0,0,0,.08)}
    .tp-agent-tab small{color:var(--muted-foreground);font-variant-numeric:tabular-nums}.tp-agent-tab .live{display:inline-block;width:7px;height:7px;margin-right:5px;border-radius:50%;background:#22c55e}
    .tp-agent-feed{min-width:0;max-height:330px;overflow:auto;padding:8px 12px}
    .tp-agent-event{display:grid;grid-template-columns:70px 118px minmax(0,1fr);gap:10px;align-items:start;padding:9px 4px;border-bottom:1px solid color-mix(in oklab,var(--border) 70%,transparent);font-size:12px}
    .tp-agent-event:last-child{border-bottom:0}.tp-agent-time{color:var(--muted-foreground);font-variant-numeric:tabular-nums}.tp-agent-kind{color:var(--muted-foreground);font-weight:600}.tp-agent-detail{min-width:0;overflow-wrap:anywhere}.tp-agent-detail strong{font-weight:600}.tp-agent-detail code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11px}
    .tp-agent-finding{color:var(--destructive);font-weight:600}.tp-agent-empty{padding:42px 12px;text-align:center;color:var(--muted-foreground);font-size:13px}
    @media(max-width:700px){.tp-agent-body{grid-template-columns:1fr}.tp-agent-list{border-right:0;border-bottom:1px solid var(--border);display:flex;overflow:auto}.tp-agent-tab{min-width:150px}.tp-agent-event{grid-template-columns:58px 88px minmax(0,1fr)}}
  `;

  const routeRunId = () => {
    const match = /^\/runs\/([0-9a-f]{32})\/live\/?$/.exec(location.pathname);
    return match ? match[1] : null;
  };

  const mountHost = () => document.querySelector("main") || document.querySelector('[role="main"]');

  const eventAgent = (event) => event.agent_group || event.session_id || event.role || "auto";
  const eventTime = (event) => event.timestamp ? new Date(event.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";
  const eventKind = (event) => ({
    session_started: "세션 시작", session_finished: "세션 종료", tool_call: "도구 호출", finding: "발견", approval_requested: "승인 대기", approval_decided: "승인 결정", message: "메시지",
  }[event.event] || event.event || "이벤트");

  const detail = (event) => {
    if (event.event === "tool_call") {
      const action = event.action || {};
      const method = action.method || "GET";
      const target = action.path || action.url || action.target || "HTTP target";
      const status = action.status_code || action.status;
      return `<strong>${escape(method)}</strong> <code>${escape(target)}</code>${status ? ` <b>${escape(status)}</b>` : ""}`;
    }
    if (event.event === "finding") {
      const finding = event.finding || {};
      const severity = finding.severity ? ` · ${finding.severity.toUpperCase()}` : "";
      const cwe = finding.cwe_id ? ` · ${finding.cwe_id}` : "";
      return `<span class="tp-agent-finding">${escape(finding.title || finding.name || "취약점 발견")}${escape(severity)}${escape(cwe)}</span>`;
    }
    return escape(event.content || event.reason || event.detail || event.status || "");
  };

  const ensureStyle = () => {
    if (document.getElementById("tp-agent-workspace-style")) return;
    const style = document.createElement("style");
    style.id = "tp-agent-workspace-style";
    style.textContent = css;
    document.head.appendChild(style);
  };

  const render = () => {
    const root = document.querySelector("[data-tp-agent-workspace]");
    if (!root) return;
    const visible = state.selected === "all" ? state.events : state.events.filter((event) => eventAgent(event) === state.selected);
    const groups = [...new Set(state.events.map(eventAgent))];
    const toolCount = state.events.filter((event) => event.event === "tool_call").length;
    const findingCount = state.events.filter((event) => event.event === "finding").length;
    const riskCount = state.events.filter((event) => {
      const severity = String(event.finding?.severity || event.severity || "").toLowerCase();
      return ["high", "critical"].includes(severity);
    }).length;
    const running = !state.events.some((event) => event.event === "session_finished") && state.events.length > 0;
    const tabs = [["all", "전체 Agent", state.events.length], ...groups.map((id) => [id, labels[id] || id, state.events.filter((event) => eventAgent(event) === id).length])]
      .map(([id, label, count]) => `<button type="button" class="tp-agent-tab${state.selected === id ? " active" : ""}" data-agent-tab="${escape(id)}"><span>${id !== "all" && running ? '<i class="live"></i>' : ""}${escape(label)}</span><small>${count}</small></button>`).join("");
    const rows = visible.slice(-120).map((event) => `<div class="tp-agent-event"><span class="tp-agent-time">${escape(eventTime(event))}</span><span class="tp-agent-kind">${escape(eventKind(event))}</span><span class="tp-agent-detail">${detail(event)}</span></div>`).join("");
    root.innerHTML = `<div class="tp-agent-head"><div><div class="tp-agent-title">실시간 Agent 작업</div><div class="tp-agent-meta">${running ? "실행 중 · 이벤트를 기다리는 중" : "저장된 실행 기록"}</div></div><div class="tp-agent-kpis"><span class="tp-agent-kpi">Agent ${groups.length}</span><span class="tp-agent-kpi">이벤트 ${state.events.length}</span><span class="tp-agent-kpi">도구 호출 ${toolCount}</span><span class="tp-agent-kpi">발견 ${findingCount}</span>${riskCount ? `<span class="tp-agent-kpi risk">고위험 ${riskCount}</span>` : ""}</div></div><div class="tp-agent-body"><nav class="tp-agent-list" aria-label="Agent 선택">${tabs}</nav><section class="tp-agent-feed" aria-live="polite">${rows || '<div class="tp-agent-empty">아직 Agent 이벤트가 없습니다.</div>'}</section></div>`;
    root.querySelectorAll("[data-agent-tab]").forEach((button) => button.addEventListener("click", () => { state.selected = button.dataset.agentTab; render(); }));
    const feed = root.querySelector(".tp-agent-feed");
    if (running && state.selected === "all") feed?.scrollTo({ top: feed.scrollHeight });
  };

  const poll = async () => {
    if (!state.runId || state.busy) return;
    state.busy = true;
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(state.runId)}/agent-events?offset=0&limit=1000`, { cache: "no-store", credentials: "include" });
      if (response.ok) {
        const body = await response.json();
        state.events = Array.isArray(body) ? body : (Array.isArray(body.events) ? body.events : (body.records || []).map((row) => row.record).filter(Boolean));
        render();
      }
    } catch { /* retry on next tick */ }
    state.busy = false;
  };

  const mount = () => {
    if (!state.runId) return;
    const host = mountHost();
    if (!host || host.querySelector("[data-tp-agent-workspace]")) return;
    ensureStyle();
    const root = document.createElement("section");
    root.dataset.tpAgentWorkspace = "true";
    root.className = "tp-agent-workspace";
    root.setAttribute("aria-label", "실시간 Agent 작업");
    const anchor = host.querySelector("section") || host.firstElementChild;
    if (anchor) host.insertBefore(root, anchor); else host.appendChild(root);
    render();
  };

  const tick = () => {
    const next = routeRunId();
    if (next !== state.runId) {
      state.runId = next;
      state.events = [];
      state.selected = "all";
      document.querySelector("[data-tp-agent-workspace]")?.remove();
    }
    if (state.runId) { mount(); void poll(); }
  };

  ensureStyle();
  tick();
  setInterval(tick, POLL_MS);
  new MutationObserver(tick).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", tick);
})();
