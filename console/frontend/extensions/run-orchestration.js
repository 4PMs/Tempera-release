// Shows what the Run's scheduler actually did, from /api/runs/{id}/orchestration (stored data only; nothing estimated).
(() => {
  "use strict";
  const POLL_MS = 2500;
  let runId = null, panel = null, timer = null;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const route = () => { const m = /^\/analysis\/([^/]+)\/flow\/?$/.exec(window.location?.pathname ?? ""); return m ? decodeURIComponent(m[1]) : null; };
  const STATE = { open: "대기", running: "실행 중", done: "완료", blocked: "완료 거부/차단", stopped: "중지", exhausted: "시간 소진", handed_off: "이관" };
  const REASON = {
    goal_completed: "목표 완료", no_executable_intent: "실행 가능한 작업 없음(목표 미완료)", stalled: "진행 정체",
    step_limit: "단계 한도", safety_step_limit: "안전 단계 한도", time_limit: "시간 제한", token_budget_exhausted: "토큰 예산 소진",
    policy_blocked: "정책 제한", operator_paused: "운영자 일시 중지", operator_stopped: "운영자 중지", execution_failed: "실행 실패",
    completion_conditions_not_met: "완료 조건 미충족", worker_claim_without_output: "Worker 완료 주장만 있고 산출 없음",
    no_observation_for_this_intent: "이 Intent의 관측 없음", dependency_not_completed: "선행 Intent 미완료", dependency_failed: "선행 Intent 실패",
  };
  const label = (v) => (v ? (REASON[v] || v) : "—");
  const time = (v) => (v ? String(v).replace("T", " ").replace(/\+00:00$/, "Z") : "—");
  const cell = (v) => `<td class="px-2 py-1 align-top">${v}</td>`;
  const head = (cols) => `<tr>${cols.map((c) => `<th class="px-2 py-1 text-left text-xs font-medium text-muted-foreground">${c}</th>`).join("")}</tr>`;

  const completion = (c) => {
    if (!c) return "—";
    const unmet = (c.unmet || []).map(esc).join(", ");
    return `${c.complete ? "충족" : "거부"} · ${esc(label(c.reason))}${c.trust && c.trust !== "none" ? ` · 증적 수준 ${esc(c.trust)}` : ""}${unmet ? `<br><span class="text-xs text-muted-foreground">${unmet}</span>` : ""}`;
  };
  const execution = (i) => i.state === "open" && i.waiting_on?.length
    ? `대기 (선행: ${i.waiting_on.map(esc).join(", ")})` : esc(STATE[i.state] || i.state) + (i.status_reason ? ` · ${esc(label(i.status_reason))}` : "");

  const render = (view) => {
    if (!view.available) return `<h3 class="m-0 text-sm font-medium">실행 구성</h3><p class="mt-2 text-sm text-muted-foreground">저장된 작업 데이터가 아직 없습니다.</p>`;
    const t = view.termination;
    const workers = view.workers.map((w) => `<tr>${cell(esc(w.worker))}${cell(esc(w.current_intent || "—"))}${cell(w.intents.length)}${cell(w.observations)}</tr>`).join("");
    const intents = view.intents.map((i) => `<tr>${cell(esc(i.intent_id))}${cell(esc(i.worker || "—"))}${cell(execution(i))}${cell(esc((i.depends_on || []).join(", ") || "—"))}${cell(time(i.started_at))}${cell(time(i.ended_at))}${cell(completion(i.completion))}${cell((i.observation_ids || []).length)}</tr>`).join("");
    const fv = view.finding_verification;
    const usage = view.model_usage || {};
    const agents = Object.entries(usage.by_agent || {}).map(([k, v]) => `${esc(k)} ${esc(v.total_tokens ?? "측정 안 됨")}`).join(" · ");
    return `<div class="px-4 py-3">
      <h3 class="m-0 text-sm font-medium">실행 구성 (Worker ${esc(view.worker_count ?? view.workers.length)}개)</h3>
      <p class="mt-2 text-sm">종료 사유: <strong>${t ? esc(label(t.reason)) : "실행 중"}</strong>${t?.error ? ` · ${esc(t.error)}` : ""}${t && t.goal_met === false ? " · 목표 미달성" : ""}</p>
      <table class="mt-3 w-full text-sm"><thead>${head(["Worker", "현재 Intent", "배정 Intent", "관측"])}</thead><tbody>${workers || `<tr>${cell("—")}${cell("")}${cell("")}${cell("")}</tr>`}</tbody></table>
      <table class="mt-3 w-full text-sm"><thead>${head(["Intent", "Worker", "상태", "선행", "시작", "종료", "독립 완료 검증", "관측"])}</thead><tbody>${intents}</tbody></table>
      <p class="mt-3 text-xs text-muted-foreground">토큰: ${agents || "기록 없음"}${usage.cost_usd != null ? ` · 비용 $${esc(usage.cost_usd)}${usage.cost_complete ? "" : " (일부 미집계)"}` : ""}. ${esc(usage.per_worker_note || "")}</p>
      <p class="mt-1 text-xs text-muted-foreground">Finding Verification(Shadow): ${fv ? esc((fv.results || []).map((r) => r.verdict || "오류").join(", ") || "결과 없음") : "이 Run에서는 실행되지 않음"} — Intent 완료 검증과 별개입니다.</p>
    </div>`;
  };

  const mount = (html) => {
    const anchor = document.querySelector('section[aria-label="Run 분석"]');
    if (!anchor) return;
    if (!panel?.isConnected) { panel = document.createElement("section"); panel.dataset.orchestration = "true"; panel.className = "border-t border-border"; anchor.after(panel); }
    panel.innerHTML = html;
  };
  const load = async () => {
    if (timer) window.clearTimeout?.(timer);
    const next = route();
    if (!next) { panel?.remove(); panel = null; runId = null; return; }
    runId = next;
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/orchestration`, { cache: "no-store" });
      if (response.ok) mount(render(await response.json()));
    } catch { /* keep the last rendering */ }
    timer = window.setTimeout(load, POLL_MS);
  };
  new MutationObserver(() => { if (route() && !panel?.isConnected) load(); }).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", load);
  load();
  if (typeof module !== "undefined") module.exports = { render, label };
})();
