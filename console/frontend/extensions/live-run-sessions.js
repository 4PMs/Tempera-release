// Reuses the existing live Run feed: group its events by logical Agent and add
// a compact session switcher above the native step timeline.
(() => {
  "use strict";
  const POLL_MS = 1500;
  const labels = { auto: "Auto", "penetration-testing": "Penetration Testing", "report-writer": "Report writer", "vulnerability-best": "Vulnerability Best" };
  let runId = null, panel = null, events = [], cursor = 0, selected = null, polling = false;
  const route = () => { const match = /^\/runs\/([^/]+)\/live\/?$/.exec(location.pathname); return match ? decodeURIComponent(match[1]) : null; };
  const agentOf = (event) => event.agent_group || event.session_id || (event.role === "planner" ? "planner" : "main");
  const nameOf = (id) => labels[id] || (id === "planner" ? "Planner" : id === "main" ? "기본 Agent" : id);
  const order = ["auto", "penetration-testing", "report-writer", "vulnerability-best", "planner", "main"];
  const summary = (event) => {
    const action = event.action;
    if (action && typeof action === "object") return [action.method, action.path || action.url || action.target, action.status_code || action.status].filter(Boolean).join(" ");
    if (event.event === "finding") return event.finding?.title || event.finding?.name || "취약점 발견";
    return event.content || event.reason || event.detail || event.status || event.event || "";
  };
  const escape = (value) => String(value ?? "").replace(/[&<>\"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const eventText = (event) => {
    const time = event.timestamp ? new Date(event.timestamp).toLocaleTimeString("ko-KR") : "";
    const kind = event.event === "tool_call" ? "도구 호출" : event.event === "finding" ? "발견" : event.event || "이벤트";
    return `<div class="flex gap-2 border-b border-border px-2 py-1 text-xs"><span class="shrink-0 whitespace-nowrap tabular-nums text-muted-foreground">${escape(time)}</span><span class="shrink-0 text-muted-foreground">${escape(kind)}</span><span class="min-w-0 flex-1 truncate">${escape(summary(event))}</span></div>`;
  };
  const grouped = () => {
    const groups = new Map();
    for (const event of events) { const id = agentOf(event); if (!groups.has(id)) groups.set(id, []); groups.get(id).push(event); }
    return [...groups.entries()].sort((a, b) => (order.indexOf(a[0]) < 0 ? 99 : order.indexOf(a[0])) - (order.indexOf(b[0]) < 0 ? 99 : order.indexOf(b[0])));
  };
  const render = () => {
    if (!panel) return;
    const groups = grouped();
    if (!groups.some(([id]) => id === selected)) selected = groups[0]?.[0] || null;
    const tabs = groups.map(([id, list]) => `<button type="button" data-agent="${escape(id)}" class="inline-flex h-6 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border-0 px-2 text-xs font-medium ${id === selected ? "bg-background text-foreground shadow-sm" : "bg-transparent text-muted-foreground hover:text-foreground"}">${escape(nameOf(id))} <span class="tabular-nums opacity-60">${list.length}</span></button>`).join("");
    const list = groups.find(([id]) => id === selected)?.[1] || [];
    panel.innerHTML = `<div class="flex flex-wrap items-center gap-0.5 rounded-lg bg-secondary p-0.5">${tabs || '<span class="px-2 text-xs text-muted-foreground">Agent 기록을 기다리는 중</span>'}</div><div class="mt-2 max-h-40 overflow-y-auto rounded-lg border border-border">${list.slice(-100).map(eventText).join("") || '<p class="m-0 px-2 py-2 text-xs text-muted-foreground">아직 Agent 이벤트가 없습니다.</p>'}</div>`;
    panel.querySelectorAll("[data-agent]").forEach((button) => button.addEventListener("click", () => { selected = button.dataset.agent; render(); }));
  };
  const poll = async () => {
    if (!runId || polling) return;
    polling = true;
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/agent-events?cursor=${cursor}&limit=500`, { cache: "no-store", credentials: "include" });
      if (response.ok) {
        const body = await response.json();
        const rows = Array.isArray(body.records) ? body.records.map((row) => row.record).filter(Boolean) : [];
        if (rows.length) events = events.concat(rows);
        if (typeof body.cursor === "number") cursor = body.cursor;
        render();
      }
    } catch { /* retry on next tick */ }
    polling = false;
  };
  const mount = () => {
    const feed = document.querySelector('section[aria-label="진행"]') || document.querySelector('section[aria-label="실시간 Agent 작업"]');
    if (!feed) { panel = null; return; }
    if (panel?.isConnected && feed.contains(panel)) return;
    panel = document.createElement("div");
    panel.className = "shrink-0 px-4 pt-3";
    feed.insertBefore(panel, feed.firstChild);
    render();
  };
  const tick = () => {
    const next = route();
    if (next !== runId) { runId = next; events = []; cursor = 0; selected = null; panel = null; }
    if (runId) { mount(); void poll(); }
  };
  setInterval(tick, POLL_MS);
  new MutationObserver(tick).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", tick);
  tick();
})();
