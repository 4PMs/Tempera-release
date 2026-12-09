// What an approval card says about who may decide and who did, from the Run's own events (GET /api/runs/{id}/agent-events).
// - approval_requested.approver == "human_only": the card says only a person can approve it (Impact-aware RoE, require_approval)
// - an AI recommendation (reason "AI recommendation (not a decision): ...") is shown as an opinion, never as a decision
// - approval_decided.decided_by: the page labels everything that is not "operator" as "시스템", so a person's decision
//   (decided_by "human") read "승인됨 · 시스템". The label is set from the event.
(() => {
  "use strict";
  const ROUTE = /^\/runs\/([0-9a-f]{32})\/live\/?$/;
  const POLL_MS = 4000;
  const MARK = "data-tp-approval";
  let runId = null, timer = null, busy = false, last = 0, events = [];

  const DECIDER = { human: "사람", operator: "사람", aitl: "AI 판정", console: "콘솔 입력", system: "시스템" };
  const REASON = {
    impact_require_approval: "Impact 정책: 승인 필요", impact_deny: "Impact 정책: 차단", roe_require_approval: "RoE: 승인 필요",
    unknown_impact: "영향을 알 수 없는 행동",
  };
  const AI_PREFIX = "AI recommendation (not a decision):";

  const info = () => {
    const byId = new Map();
    for (const event of events) {
      if (!event?.approval_id) continue;
      const row = byId.get(event.approval_id) || {};
      if (event.event === "approval_requested") Object.assign(row, { approver: event.approver, reasonCode: event.reason_code, note: event.reason });
      if (event.event === "approval_decided") Object.assign(row, { status: event.status, decidedBy: event.decided_by });
      byId.set(event.approval_id, row);
    }
    return byId;
  };

  const note = (card, key, text, after) => {
    let el = card.querySelector(`[${MARK}="${key}"]`);
    if (!text) { el?.remove(); return; }
    if (!el) {
      el = document.createElement("p");
      el.setAttribute(MARK, key);
      el.className = "m-0 text-xs text-muted-foreground";
      after.after(el);
    }
    if (el.textContent !== text) el.textContent = text;
  };

  const relabel = () => {
    if (!ROUTE.test(location.pathname)) return;
    const approvals = info();
    for (const card of document.querySelectorAll("article")) {
      const title = card.querySelector("b");
      if (!title || title.textContent.trim() !== "승인 요청") continue;
      const number = /#(\d+)/.exec(card.querySelector("kbd")?.textContent || "")?.[1];
      const row = number ? approvals.get(`ap-${number}`) : null;
      if (!row) continue;
      const actionLine = card.children[1] || title.parentElement;
      if (row.approver === "human_only") {
        const why = row.reasonCode ? ` (${REASON[row.reasonCode] || row.reasonCode.replace(/_/g, " ")})` : "";
        note(card, "human", `사람만 승인할 수 있습니다${why}. AI와 자동 승인은 이 요청을 결정하지 않습니다.`, actionLine);
      }
      const ai = typeof row.note === "string" && row.note.startsWith(AI_PREFIX) ? row.note.slice(AI_PREFIX.length).trim() : "";
      note(card, "ai", ai ? `AI 권고(참고 의견, 결정 아님): ${ai}` : "", card.querySelector(`[${MARK}="human"]`) || actionLine);
      const status = card.querySelector('p[role="status"]');
      if (status && row.decidedBy && DECIDER[row.decidedBy]) {
        // React renders " · 시스템" and " · 15:30:26" as separate text nodes
        for (const node of status.childNodes) {
          if (node.nodeType !== 3) continue;
          const next = node.textContent.replace(/^ · (시스템|운영자)$/, ` · ${DECIDER[row.decidedBy]}`);
          if (next !== node.textContent) node.textContent = next;
        }
      }
    }
  };

  const load = async () => {
    if (busy) return;
    busy = true;
    last = Date.now();
    try {
      window.clearTimeout(timer);
      const match = ROUTE.exec(location.pathname);
      if (!match) { runId = null; events = []; return; }
      runId = match[1];
      try {
        const response = await fetch(`/api/runs/${runId}/agent-events`, { cache: "no-store" });
        if (response.ok) { const data = await response.json(); events = Array.isArray(data) ? data : data.events || []; relabel(); }
      } catch { /* keep what is known */ }
      timer = window.setTimeout(load, POLL_MS);
    } finally { busy = false; }
  };

  let queued = false;
  new MutationObserver(() => {
    const match = ROUTE.exec(location.pathname);
    if (match && match[1] !== runId && Date.now() - last > 1000) load();
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; relabel(); });
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
  window.addEventListener("popstate", load);
  load();
})();
