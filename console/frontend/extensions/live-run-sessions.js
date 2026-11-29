// The live Run feed mixes the Planner's thoughts and every Worker's actions into
// one chronological list, so a Run with several Workers reads as one long shuffled
// feed with no way to look at just one of them. This adds a session switcher
// above the feed — Main Agent, Planner, one tab per Worker — grouping events the
// same way the finished-Run analysis page already does (session_id, then
// role/intent_id), so it reads the way ARTEX's session list does.
(() => {
  "use strict";
  const POLL_MS = 2500;
  const FEED_LABEL = "진행";

  let runId = null;
  let panel = null;
  let events = [];
  let cursor = 0;
  let selected = null;
  let polling = false;
  let lastRequested = null;

  const routeRunId = () => {
    const match = /^\/runs\/([^/]+)\/live\/?$/.exec(location.pathname);
    return match ? decodeURIComponent(match[1]) : null;
  };

  const sessionKey = (event) =>
    event.session_id || (event.role === "planner" ? "planner" : event.intent_id ? `worker:${event.intent_id}` : "main");
  const AGENT_LABELS = {
    auto: "Auto", "penetration-testing": "Penetration Testing",
    "report-writer": "Report writer", "vulnerability-best": "Vulnerability Best",
  };
  const requestedSession = () => new URLSearchParams(location.search).get("session");
  const sessionLabel = (key) =>
    AGENT_LABELS[key] ? AGENT_LABELS[key] : key === "planner" ? "Planner" : key === "main" ? "기본 Agent" : key.startsWith("worker:") ? `Worker · ${key.slice(7)}` : key;
  const sessionRank = (key) => (key === "planner" ? 0 : key === "main" ? 1 : 2);

  const summaryOf = (event) => {
    const action = event.action;
    if (action && typeof action === "object") {
      const parts = [action.method, action.path || action.url, action.action].filter((part) => typeof part === "string");
      if (parts.length) return parts.join(" ");
    }
    if (typeof event.intent === "string") return event.intent;
    if (typeof event.reason === "string") return event.reason;
    if (typeof event.error_type === "string") return event.error_type;
    if (typeof event.event === "string") return event.event;
    return "";
  };

  const escapeHtml = (text) =>
    String(text).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);

  const reset = () => { events = []; cursor = 0; selected = requestedSession(); };

  const groupedSessions = () => {
    const grouped = new Map();
    for (const event of events) {
      const key = sessionKey(event);
      if (!grouped.has(key)) grouped.set(key, []);
      grouped.get(key).push(event);
    }
    return [...grouped.entries()].sort((a, b) => sessionRank(a[0]) - sessionRank(b[0]) || a[0].localeCompare(b[0]));
  };

  const render = () => {
    if (!panel) return;
    const sessions = groupedSessions();
    if (sessions.length && !sessions.some(([key]) => key === selected)) selected = sessions[0][0];

    const tabs = sessions.map(([key, list]) => {
      const active = key === selected;
      const cls = active
        ? "inline-flex h-6 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border-0 px-2 text-xs font-medium shadow-sm bg-background text-foreground"
        : "inline-flex h-6 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border-0 px-2 text-xs font-medium bg-transparent text-muted-foreground hover:text-foreground";
      return `<button type="button" data-tempera-session="${escapeHtml(key)}" class="${cls}">${escapeHtml(sessionLabel(key))} <span class="tabular-nums opacity-60">${list.length}</span></button>`;
    }).join("");

    const rows = (sessions.find(([key]) => key === selected)?.[1] ?? []).slice(-80).map((event) => {
      const time = event.timestamp ? new Date(event.timestamp).toLocaleTimeString() : "";
      const text = summaryOf(event);
      return `<div class="flex gap-2 border-b border-border px-2 py-1 text-xs"><span class="shrink-0 whitespace-nowrap tabular-nums text-muted-foreground">${escapeHtml(time)}</span><span class="min-w-0 flex-1 truncate">${escapeHtml(text)}</span></div>`;
    }).join("");

    panel.innerHTML =
      `<div class="flex flex-wrap items-center gap-0.5 rounded-lg bg-secondary p-0.5">${tabs || '<span class="px-2 text-xs text-muted-foreground">세션을 기다리는 중</span>'}</div>` +
      `<div class="mt-2 max-h-40 overflow-y-auto rounded-lg border border-border">${rows || '<p class="m-0 px-2 py-2 text-xs text-muted-foreground">아직 이 세션의 기록이 없습니다</p>'}</div>`;

    for (const button of panel.querySelectorAll("[data-tempera-session]")) {
      button.addEventListener("click", () => { selected = button.dataset.temperaSession; render(); });
    }
  };

  const poll = async () => {
    if (polling || !runId) return;
    polling = true;
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/agent-events?cursor=${cursor}&limit=500`, {
        cache: "no-store", credentials: "include",
      });
      if (response.ok) {
        const body = await response.json();
        const rows = Array.isArray(body.records) ? body.records.map((row) => row.record).filter(Boolean) : [];
        if (rows.length) events = events.concat(rows);
        if (typeof body.cursor === "number" && body.cursor > cursor) cursor = body.cursor;
      }
    } catch {
      // the next tick retries; the main feed's own connection banner already covers connectivity issues
    }
    polling = false;
    render();
  };

  const mount = () => {
    const feed = document.querySelector(`section[aria-label="${FEED_LABEL}"]`);
    if (!feed) { panel = null; return false; }
    if (panel && panel.isConnected && feed.contains(panel)) return true;
    panel = document.createElement("div");
    panel.dataset.temperaLiveSessions = "true";
    panel.className = "shrink-0 px-4 pt-3";
    feed.insertBefore(panel, feed.firstChild);
    render();
    return true;
  };

  const tick = () => {
    const next = routeRunId();
    if (next !== runId) { runId = next; reset(); panel = null; }
    else if (runId) {
      const wanted = requestedSession();
      if (wanted && wanted !== selected && wanted !== lastRequested) selected = wanted;
      lastRequested = wanted;
    }
    if (!runId) return;
    if (mount()) void poll();
  };

  setInterval(tick, POLL_MS);
  tick();
})();
