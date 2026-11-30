// Adds ARTEX-style timestamps and delete actions to the Console Run history.
(() => {
  "use strict";

  const POLL_MS = 1500;
  const DATE_FORMAT = new Intl.DateTimeFormat(undefined, {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
  const relative = (value) => {
    const time = new Date(value).getTime();
    if (!Number.isFinite(time)) return "";
    const seconds = Math.max(0, Math.floor((Date.now() - time) / 1000));
    if (seconds < 60) return "방금 전";
    if (seconds < 3600) return `${Math.floor(seconds / 60)}분 전`;
    if (seconds < 86400) return `${Math.floor(seconds / 3600)}시간 전`;
    if (seconds < 604800) return `${Math.floor(seconds / 86400)}일 전`;
    return DATE_FORMAT.format(new Date(time));
  };
  const escape = (value) => String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

  let runs = [];
  let loaded = false;
  let refreshing = false;

  const load = async () => {
    if (refreshing) return;
    refreshing = true;
    try {
      const response = await fetch("/api/runs?limit=200", { cache: "no-store", credentials: "include" });
      if (response.ok) {
        const body = await response.json();
        runs = Array.isArray(body) ? body : [];
        loaded = true;
        repairDeletedSelection();
        decorate();
      }
    } finally {
      refreshing = false;
    }
  };

  const repairDeletedSelection = () => {
    const ids = [...(document.body.textContent || "").matchAll(/\b[a-f0-9]{32}\b/g)].map((match) => match[0]);
    const known = new Set(runs.map((run) => run.run_id));
    if (ids.some((id) => !known.has(id))) window.location.assign("/analysis");
  };

  const findRun = (text, index) => {
    const candidates = runs.filter((run) => {
      const model = String(run.model || "").trim();
      const scenario = String(run.scenario || "").trim();
      return (model && text.includes(model)) || (scenario && text.includes(scenario));
    });
    return candidates[index] || runs[index] || null;
  };

  const confirmDelete = () => new Promise((resolve) => {
    const backdrop = document.createElement("div");
    backdrop.className = "fixed inset-0 z-[5000] grid place-items-center bg-black/40 p-4";
    // The split-pane handle has its own stacking context in the app. Keep the
    // confirmation surface above it even when this extension is loaded outside
    // the compiled Tailwind class graph.
    Object.assign(backdrop.style, { position: "fixed", inset: "0", zIndex: "2147483647" });
    backdrop.innerHTML = `<div role="dialog" aria-modal="true" aria-labelledby="tempera-delete-title" class="w-full max-w-md rounded-xl border border-border bg-background p-5 shadow-2xl"><h2 id="tempera-delete-title" class="m-0 text-base font-semibold">Run 삭제</h2><p class="mt-2 text-sm text-muted-foreground">이 Run을 삭제할까요?</p><div class="mt-5 flex justify-end gap-2"><button type="button" data-cancel class="inline-flex h-9 items-center justify-center rounded-lg border border-input bg-background px-4 text-sm font-medium hover:bg-accent">취소</button><button type="button" data-confirm class="inline-flex h-9 items-center justify-center rounded-lg bg-destructive px-4 text-sm font-medium text-destructive-foreground hover:opacity-90">삭제</button></div></div>`;
    const close = (value) => { backdrop.remove(); resolve(value); };
    backdrop.addEventListener("click", (event) => { if (event.target === backdrop) close(false); });
    backdrop.querySelector("[data-cancel]").addEventListener("click", () => close(false));
    backdrop.querySelector("[data-confirm]").addEventListener("click", () => close(true));
    document.body.appendChild(backdrop);
    backdrop.querySelector("[data-cancel]").focus();
  });

  const nameOverrides = new Map();
  const titleSpan = (item) => item.querySelector("button span.font-medium");
  const applyName = (item, run) => {
    const title = titleSpan(item);
    const name = nameOverrides.get(run.run_id);
    if (title && name && title.textContent !== name) title.textContent = name;
  };

  const askName = (current) => new Promise((resolve) => {
    const backdrop = document.createElement("div");
    Object.assign(backdrop.style, { position: "fixed", inset: "0", zIndex: "2147483647", display: "grid", placeItems: "center", padding: "16px", background: "rgba(0,0,0,.4)" });
    backdrop.innerHTML = `<form role="dialog" aria-modal="true" aria-labelledby="tempera-rename-title" class="w-full max-w-md rounded-xl border border-border bg-background p-5 shadow-2xl" style="width:100%;max-width:420px"><h2 id="tempera-rename-title" class="m-0 text-base font-semibold">Run 이름 변경</h2><input data-name maxlength="80" autocomplete="off" placeholder="목록에서 이 Run을 알아보기 쉬운 이름" class="mt-3 w-full rounded-lg border border-input bg-background px-3 text-sm" style="height:36px;margin-top:12px;width:100%;box-sizing:border-box" /><p class="mt-2 text-xs text-muted-foreground">비워 두면 요청 내용으로 자동 지정됩니다. 모델·시나리오는 부가 정보로 따로 표시됩니다.</p><div class="mt-5 flex justify-end gap-2" style="margin-top:16px"><button type="button" data-cancel class="inline-flex h-9 items-center justify-center rounded-lg border border-input bg-background px-4 text-sm font-medium hover:bg-accent">취소</button><button type="submit" class="inline-flex h-9 items-center justify-center rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground hover:opacity-90">저장</button></div></form>`;
    const input = backdrop.querySelector("[data-name]");
    input.value = current;
    const close = (value) => { backdrop.remove(); resolve(value); };
    backdrop.addEventListener("click", (event) => { if (event.target === backdrop) close(null); });
    backdrop.addEventListener("keydown", (event) => { if (event.key === "Escape") close(null); });
    backdrop.querySelector("[data-cancel]").addEventListener("click", () => close(null));
    backdrop.querySelector("form").addEventListener("submit", (event) => { event.preventDefault(); close(input.value); });
    document.body.appendChild(backdrop);
    input.focus();
    input.select();
  });

  const renameRun = async (run, item) => {
    const title = titleSpan(item);
    const value = await askName(nameOverrides.get(run.run_id) || title?.textContent || "");
    if (value === null) return;
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(run.run_id)}/name`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ name: value }),
      });
      if (!response.ok) throw new Error(await response.text());
      const body = await response.json();
      if (body.name) nameOverrides.set(run.run_id, body.name);
      else nameOverrides.delete(run.run_id);
      if (body.name) applyName(item, run);
      else window.location.reload();
    } catch (error) {
      window.alert(error instanceof Error ? error.message : "이름을 바꾸지 못했습니다.");
    }
  };

  const openMenu = (anchor, run, item) => {
    document.querySelector("[data-tempera-run-menu]")?.remove();
    const rect = anchor.getBoundingClientRect();
    const menu = el("div", `position:fixed;top:${rect.bottom + 4}px;left:${Math.max(8, rect.right - 140)}px;z-index:2147483646;min-width:140px;padding:4px;border:1px solid var(--border);border-radius:8px;background:var(--popover);color:var(--popover-foreground);box-shadow:0 8px 24px rgba(0,0,0,.14)`);
    menu.dataset.temperaRunMenu = "true";
    menu.setAttribute("role", "menu");
    const addItem = (label, danger, disabled, handler) => {
      const entry = el("button", `display:block;width:100%;text-align:left;padding:7px 10px;border:0;border-radius:6px;background:transparent;font:inherit;font-size:13px;cursor:${disabled ? "not-allowed" : "pointer"};opacity:${disabled ? ".5" : "1"};color:${danger ? "var(--destructive, #dc2626)" : "inherit"}`, label);
      entry.type = "button";
      entry.setAttribute("role", "menuitem");
      entry.disabled = disabled;
      entry.addEventListener("mouseenter", () => { if (!disabled) entry.style.background = "var(--accent)"; });
      entry.addEventListener("mouseleave", () => { entry.style.background = "transparent"; });
      entry.addEventListener("click", (event) => { event.preventDefault(); event.stopPropagation(); menu.remove(); handler(); });
      menu.appendChild(entry);
    };
    addItem("이름 변경", false, false, () => void renameRun(run, item));
    addItem("삭제", true, ["running", "queued", "pending", "starting"].includes(run.status), () => void deleteRun(run, item, anchor));
    document.body.appendChild(menu);
    const dismiss = (event) => {
      if (menu.contains(event.target)) return;
      menu.remove();
      document.removeEventListener("pointerdown", dismiss, true);
    };
    document.addEventListener("pointerdown", dismiss, true);
  };

  const deleteRun = async (run, item, button) => {
    if (!run || ["running", "queued", "pending", "starting"].includes(run.status)) return;
    if (!(await confirmDelete())) return;
    button.disabled = true;
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(run.run_id)}`, {
        method: "DELETE",
        credentials: "include",
      });
      if (!response.ok) throw new Error(await response.text());
      const wasSelected = item.querySelector('[aria-current="page"]') !== null;
      item.remove();
      runs = runs.filter((entry) => entry.run_id !== run.run_id);
      window.dispatchEvent(new CustomEvent("tempera-runs-changed"));
      // The main React view can still hold the deleted Run in its selection.
      // Reloading returns it to the durable list instead of polling 404s forever.
      if (wasSelected) window.location.assign("/analysis");
    } catch (error) {
      button.disabled = false;
      window.alert(error instanceof Error ? error.message : "Run을 삭제하지 못했습니다.");
    }
  };

  // --- Run as a folder: expanding a Run lists its Agent events (ARTEX-style). ---
  const AGENT_LABELS = {
    auto: "Auto",
    "penetration-testing": "Penetration Testing",
    "report-writer": "Report writer",
    "vulnerability-best": "Vulnerability Best",
  };
  const ACTIVE = ["running", "queued", "pending", "starting"];
  const EVENT_DATE = new Intl.DateTimeFormat("ko-KR", {
    month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
  const refreshers = new Map();
  const chevronIcon = (size) => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));
    svg.setAttribute("aria-hidden", "true");
    svg.style.cssText = "display:block;transition:transform .15s ease-out";
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", "M6 3.5 10.5 8 6 12.5");
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", "currentColor");
    path.setAttribute("stroke-width", "1.5");
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("stroke-linejoin", "round");
    svg.appendChild(path);
    return svg;
  };

  const fetchEvents = async (run) => {
    try {
      const response = await fetch(
        `/api/runs/${encodeURIComponent(run.run_id)}/agent-events?offset=0&limit=500`,
        { cache: "no-store", credentials: "include" },
      );
      if (!response.ok) return null;
      const body = await response.json();
      return Array.isArray(body.events) ? body.events : [];
    } catch {
      return null;
    }
  };

  const el = (tag, css, text) => {
    const node = document.createElement(tag);
    if (css) node.style.cssText = css;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  const openSession = (run, sessionId) => {
    const query = sessionId ? `?session=${encodeURIComponent(sessionId)}` : "";
    window.history.pushState(null, "", `/runs/${encodeURIComponent(run.run_id)}/live${query}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  };

  const groupState = new Map(); // `${run_id}:${agent}` -> open?

  const agentFolder = (run, agentId, rows, firstOpen) => {
    const key = `${run.run_id}:${agentId}`;
    if (!groupState.has(key)) groupState.set(key, firstOpen);
    let open = groupState.get(key);
    const wrap = el("div", "min-width:0");
    const head = el("button", "display:flex;align-items:center;gap:8px;width:100%;padding:6px 8px;border:0;border-radius:6px;background:transparent;color:var(--muted-foreground);cursor:pointer;font:inherit;font-size:13px;text-align:left");
    head.type = "button";
    const arrow = el("span", "flex:none;display:grid;place-items:center;width:12px;height:16px");
    arrow.appendChild(chevronIcon(12));
    const name = el("span", "flex:1 1 0%;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap", AGENT_LABELS[agentId] || agentId);
    const num = el("span", "flex:none;font-size:11px", String(rows.length));
    head.append(arrow, name, num);
    const body = el("div", "padding-left:20px");
    const sync = () => {
      body.style.display = open ? "block" : "none";
      arrow.firstChild.style.transform = open ? "rotate(90deg)" : "none";
      head.setAttribute("aria-expanded", String(open));
    };
    head.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      open = !open;
      groupState.set(key, open);
      sync();
    });
    const MAX = 30;
    for (const { event, n } of rows.slice(-MAX).reverse()) {
      const sessionId = event.session_id || agentId;
      const row = el("button", "display:block;width:100%;text-align:left;padding:5px 8px;border:0;border-radius:6px;background:transparent;color:inherit;cursor:pointer;min-width:0;font:inherit");
      row.type = "button";
      row.title = "이 세션 열기";
      row.addEventListener("mouseenter", () => { row.style.background = "var(--accent)"; });
      row.addEventListener("mouseleave", () => { row.style.background = "transparent"; });
      row.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); openSession(run, sessionId); });
      // What was asked and what came back, not the event type: "GET /ftp/ → 200" with its purpose beneath.
      const isCall = event.event === "tool_call";
      const title = (isCall ? event.content : (event.content || event.event)) || (isCall ? "HTTP request" : "Agent event");
      row.appendChild(el("div", `font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap${isCall ? ";font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px" : ""}`, title));
      const when = event.timestamp ? EVENT_DATE.format(new Date(event.timestamp)) : "";
      const purpose = isCall && event.intent && event.intent !== event.content ? event.intent : "";
      if (purpose) row.appendChild(el("div", "font-size:12px;color:var(--muted-foreground);overflow:hidden;text-overflow:ellipsis;white-space:nowrap", purpose));
      row.appendChild(el("div", "font-size:11px;color:var(--muted-foreground);white-space:nowrap", [when, `#${n}`].filter(Boolean).join(" ")));
      body.appendChild(row);
    }
    if (rows.length > MAX) {
      body.appendChild(el("div", "padding:4px 8px;font-size:11px;color:var(--muted-foreground)", `최근 ${MAX}개만 표시 (전체 ${rows.length}개)`));
    }
    wrap.append(head, body);
    sync();
    return wrap;
  };

  const renderEvents = (panel, events, count, run) => {
    panel.replaceChildren();
    count.textContent = events.length ? String(events.length) : "";
    if (!events.length) {
      panel.appendChild(el("div", "padding:6px 8px;font-size:12px;color:var(--muted-foreground)", "에이전트 기록이 없습니다"));
      return;
    }
    const groups = new Map();
    events.forEach((event, index) => {
      const agentId = event.agent_group || event.worker_role || event.role || "auto";
      if (!groups.has(agentId)) groups.set(agentId, []);
      groups.get(agentId).push({ event, n: index + 1 });
    });
    const order = Object.keys(AGENT_LABELS);
    const ids = [...groups.keys()].sort((a, b) => {
      const ia = order.indexOf(a), ib = order.indexOf(b);
      return (ia < 0 ? order.length : ia) - (ib < 0 ? order.length : ib);
    });
    // Unfold the agent that acted last so a freshly opened Run shows something useful.
    const latest = events[events.length - 1];
    const latestId = latest.agent_group || latest.worker_role || latest.role || "auto";
    for (const id of ids) panel.appendChild(agentFolder(run, id, groups.get(id), id === latestId));
  };

  const makeFolder = (item, button, run, action) => {
    const chevron = el("button", "position:absolute;left:4px;top:12px;z-index:1;display:grid;place-items:center;width:20px;height:20px;padding:0;border:0;border-radius:4px;background:transparent;cursor:pointer;color:var(--muted-foreground);line-height:1", "");
    chevron.appendChild(chevronIcon(16));
    chevron.dataset.temperaChevron = "true";
    chevron.type = "button";
    chevron.setAttribute("aria-label", "에이전트 기록 펼치기");
    chevron.setAttribute("aria-expanded", "false");
    const count = el("span", "flex:none;font-size:11px;color:var(--muted-foreground);padding:0 2px");
    const panel = el("div", "padding:0 4px 8px 20px;display:none");
    let open = false;
    let fetchedOnce = false;

    const refresh = async () => {
      if (!open) return;
      if (fetchedOnce && !ACTIVE.includes(run.status)) return;
      const events = await fetchEvents(run);
      if (events) { fetchedOnce = true; renderEvents(panel, events, count, run); }
    };
    const setOpen = (next) => {
      open = next;
      panel.style.display = open ? "block" : "none";
      chevron.firstChild.style.transform = open ? "rotate(90deg)" : "none";
      chevron.setAttribute("aria-expanded", String(open));
      if (open) {
        if (!fetchedOnce) panel.replaceChildren(el("div", "padding:6px 8px;font-size:12px;color:var(--muted-foreground)", "불러오는 중…"));
        void refresh();
      }
    };

    chevron.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      setOpen(!open);
      chevron.blur();
    });
    // Opening a Run (title click) also unfolds its contents; never collapses it.
    button.addEventListener("click", () => { if (!open) setOpen(true); });

    item.insertBefore(chevron, button);
    item.appendChild(panel);
    refreshers.set(run.run_id, { item, refresh });
    if (item.querySelector('[aria-current="page"]')) setOpen(true);
  };

  const refreshOpenFolders = () => {
    for (const [id, entry] of refreshers) {
      if (!entry.item.isConnected) { refreshers.delete(id); continue; }
      void entry.refresh();
    }
  };

  const decorate = () => {
    if (!loaded) return;
    const aside = document.querySelector('aside[aria-label="Run 목록"]');
    if (!aside) return;
    const items = [...aside.querySelectorAll(":scope > div:last-child li")];
    let visibleIndex = 0;
    for (const item of items) {
      if (item.dataset.temperaHistoryAction === "true") {
        const known = [...refreshers.entries()].find(([, entry]) => entry.item === item);
        if (known) applyName(item, { run_id: known[0] });
        const stop = item.querySelector('button[aria-label="중단"]');
        const row = item.querySelector("button:not([data-tempera-chevron])");
        if (stop && row) { stop.style.right = "32px"; row.style.paddingRight = "60px"; }
        else if (row) row.style.paddingRight = "32px";
        continue;
      }
      const button = item.querySelector("button:not([data-tempera-chevron])");
      if (!button) continue;
      const run = findRun(item.textContent || "", visibleIndex++);
      if (!run) continue;
      item.dataset.temperaHistoryAction = "true";
      const content = item.querySelector("button > span:last-child");
      if (content && run.started_at) {
        const date = document.createElement("span");
        date.className = "block truncate text-[11px] text-muted-foreground";
        date.title = new Date(run.started_at).toLocaleString();
        date.textContent = DATE_FORMAT.format(new Date(run.started_at));
        content.appendChild(date);
      }
      const action = document.createElement("button");
      action.type = "button";
      action.addEventListener("mouseenter", () => { action.style.background = "var(--accent)"; });
      action.addEventListener("mouseleave", () => { action.style.background = "transparent"; });
      action.title = "Run 메뉴";
      action.setAttribute("aria-label", "Run 메뉴");
      action.setAttribute("aria-haspopup", "menu");
      action.textContent = "⋯";
      action.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        openMenu(action, run, item);
      });
      // Row grid (4px steps): 4 chevron gutter · button · 4 menu gutter, inside one highlight.
      item.style.position = "relative";
      button.style.width = "100%";
      button.style.paddingLeft = "28px";
      button.style.paddingRight = "32px";
      action.style.cssText = "position:absolute;right:4px;top:10px;display:grid;place-items:center;width:24px;height:24px;padding:0;border:0;border-radius:6px;background:transparent;font-size:16px;line-height:1;color:var(--muted-foreground);cursor:pointer";
      item.appendChild(action);
      makeFolder(item, button, run, action);
    }
  };

  const observer = new MutationObserver(decorate);
  observer.observe(document.body, { childList: true, subtree: true });
  window.addEventListener("tempera-runs-changed", () => void load());
  void load();
  setInterval(() => { void load(); decorate(); }, POLL_MS);
  setInterval(refreshOpenFolders, 4000);
})();
