// One line under the live Run's header: how many Workers, what each is doing now, Coverage, tokens against the budget. The numbers
// and wording come from run-orchestration.js (same endpoints, same words); the full tables stay in Run analysis.
(() => {
  "use strict";
  const ROUTE = /^\/runs\/([0-9a-f]{32})\/live\/?$/;
  const POLL_MS = 3000;
  let runId = null, row = null, timer = null, lastHtml = "", busy = false, last = 0;

  const shared = () => window.TemperaOrchestration;
  const now = (view) => {
    const esc = shared().esc;
    const byId = new Map((view.intents || []).map((i) => [i.intent_id, i]));
    return (view.workers || []).filter((w) => w.current_intent).slice(0, 3).map((w) => {
      const intent = byId.get(w.current_intent) || {};
      const goal = (intent.completion_conditions || [])[0];
      return `<span title="${esc(goal || "")}">${esc(w.worker)}: ${esc(w.current_intent)}${intent.methodology_id ? ` (${esc(intent.methodology_id)})` : ""}</span>`;
    });
  };

  // What happened to each instruction the operator sent: counts, and the reason for every one that did not go through.
  const STATE = { queued: "접수됨", processing: "전달됨", applied: "반영됨", rejected: "거부됨", failed: "반영 실패" };
  const REASON = {
    attempts_to_change_policy: "정책 변경 시도", attempts_to_decide_approvals: "승인 결정 시도", run_stopped: "Run이 종료됨",
    too_long: "지시가 너무 김", empty_instruction: "내용 없음",
  };
  const why = (reason) => {
    if (!reason) return "";
    const [code, ...rest] = String(reason).split(":");
    const detail = rest.join(":").trim();
    if (REASON[code]) return REASON[code];
    if (code === "outside_scope") return `범위 밖${detail ? ` (${detail})` : ""}`;
    if (code === "plan_refused") return `계획이 거부함${detail ? `: ${detail}` : ""}`;
    if (code === "partly_refused") return `일부만 반영${detail ? `: ${detail}` : ""}`;
    if (code === "planner_error") return `계획 오류${detail ? ` (${detail})` : ""}`;
    return String(reason);
  };
  const steer = (list) => {
    if (!list || !list.length) return "";
    const esc = shared().esc;
    const count = (state) => list.filter((i) => i.state === state).length;
    const parts = Object.keys(STATE).filter((state) => count(state)).map((state) => `${STATE[state]} ${count(state)}`);
    const problems = list.filter((i) => i.state === "rejected" || i.state === "failed" || (i.state === "applied" && i.reason)).slice(-3);
    const lines = problems.map((i) => {
      const text = String(i.text || "").replace(/\s+/g, " ").slice(0, 36);
      return `<span title="${esc(i.text || "")}">#${esc(i.id)} ${esc(STATE[i.state] || i.state)} — ${esc(why(i.reason))} (${esc(text)}${String(i.text || "").length > 36 ? "…" : ""})</span>`;
    });
    return `<div style="display:flex;flex-wrap:wrap;gap:2px 16px;color:var(--muted-foreground)"><span>지시 ${list.length}건</span><span>${esc(parts.join(" · "))}</span>${lines.join("")}</div>`;
  };

  // The policy decisions on this Run's actions, as counted from what the Agent and the Console stored (GET /api/runs/{id}/policy-trace). A
  // person's pending approval comes first: it is what the Run is waiting for. A kind with none is not shown, and a Run that is still going
  // includes append-only WorkerObservation records while the Run is live; the final result adds the terminal-only fields.
  const CHIPS = [["awaiting_approval", "승인 대기"], ["impact_blocked", "Impact 정책 차단"], ["scope_blocked", "범위 이탈 시도 차단"],
    ["policy_denied", "정책 차단(기타)"], ["scope_instruction_refused", "범위 밖 지시 거부"], ["duplicate_removed", "중복 작업 제거"], ["not_executable", "실행 불가"], ["response_withheld", "응답 증적 없음"]];
  const decisions = (trace) => {
    if (!trace?.available) return "";
    const counts = trace.counts || {};
    const proofs = (trace.items || []).filter((i) => i.safe_proof).length;
    const parts = CHIPS.filter(([kind]) => counts[kind]).map(([kind, name]) => `<span${kind === "awaiting_approval" ? ' style="color:var(--foreground);font-weight:500"' : ""}>${name} ${counts[kind]}</span>`);
    if (proofs) parts.push(`<span>Safe Proof ${proofs}</span>`);
    return parts.length ? `<div style="display:flex;flex-wrap:wrap;gap:2px 16px;color:var(--muted-foreground)"><span>정책 판정</span>${parts.join("")}</div>` : "";
  };

  const html = (view, instructions, trace) => {
    const doing = now(view);
    const extra = (view.workers || []).filter((w) => w.current_intent).length - doing.length;
    return `<div style="display:flex;flex-wrap:wrap;gap:2px 8px;align-items:center;font-variant-numeric:tabular-nums">${shared().summaryLine(view)}</div>
      ${doing.length ? `<div style="display:flex;flex-wrap:wrap;gap:2px 16px;color:var(--muted-foreground)"><span>지금</span>${doing.join("")}${extra > 0 ? `<span>외 ${extra}개</span>` : ""}</div>` : ""}${decisions(trace)}${steer(instructions)}`;
  };

  const place = (markup) => {
    const header = document.querySelector("main > header");
    if (!header) return;
    if (!row?.isConnected) {
      row = document.createElement("div");
      row.id = "tp-live-summary";
      row.setAttribute("role", "status");
      row.setAttribute("aria-label", "실행 구성 요약");
      // The header above is shrink-0 in a column that fills the page; this row must not take space from the chat below it.
      row.style.cssText = "flex:none;display:flex;flex-direction:column;gap:2px;padding:6px 16px;border-bottom:1px solid var(--border);font-size:12px;line-height:1.5";
      header.after(row);
      lastHtml = "";
    }
    if (markup !== lastHtml) { row.innerHTML = markup; lastHtml = markup; }
  };

  const load = async () => {
    if (busy) return;
    busy = true;
    last = Date.now();
    try { await run(); } finally { busy = false; }
  };
  const run = async () => {
    window.clearTimeout(timer);
    const match = ROUTE.exec(location.pathname);
    if (!match || !shared()) { row?.remove(); row = null; runId = null; return; }
    runId = match[1];
    try {
      const get = (path) => fetch(`/api/runs/${runId}/${path}`, { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
      const [view, steered, trace] = await Promise.all([shared().fetchView(runId), get("instructions"), get("policy-trace")]);
      if (view?.available) {
        place(html(view, steered?.instructions, trace));
        // the detail panel shows the same counts in its title, without asking again
        window.dispatchEvent(new CustomEvent("tp-live-trace", { detail: { runId, counts: trace?.counts || {} } }));
      } else { row?.remove(); row = null; }
    } catch { /* keep the last line */ }
    timer = window.setTimeout(load, POLL_MS);
  };

  new MutationObserver(() => {
    const match = ROUTE.exec(location.pathname);
    if (match && (match[1] !== runId || !row?.isConnected) && Date.now() - last > 1000) load();
    if (!match && row) { row.remove(); row = null; runId = null; window.clearTimeout(timer); }
  }).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", load);
  load();
})();
