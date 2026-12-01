// Shows what the Run's scheduler actually did, from /api/runs/{id}/orchestration (stored data only; nothing estimated).
(() => {
  "use strict";
  const POLL_MS = 2500;
  let runId = null, panel = null, timer = null;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const route = () => { const m = /^\/analysis\/([^/]+)\/flow\/?$/.exec(window.location?.pathname ?? ""); return m ? decodeURIComponent(m[1]) : null; };
  const STATE = { open: "대기", running: "실행 중", done: "완료", blocked: "완료 거부/차단", stopped: "중지", exhausted: "시간 소진", handed_off: "이관" };
  const REASON = {
    goal_completed: "목표 완료", partial_complete: "부분 완료(일부 Coverage 확보 후 진전 없음)", no_executable_intent: "실행 가능한 작업 없음(목표 미완료)", stalled: "진행 정체",
    step_limit: "단계 한도", safety_step_limit: "안전 단계 한도", time_limit: "시간 제한", token_budget_exhausted: "토큰 예산 소진",
    policy_blocked: "정책 제한", operator_paused: "운영자 일시 중지", operator_stopped: "운영자 중지", execution_failed: "실행 실패",
    completion_conditions_not_met: "완료 조건 미충족", worker_claim_without_output: "Worker 완료 주장만 있고 산출 없음",
    resource_conflict: "공유 자원 사용 중", roe_blocked: "RoE 범위 밖", verification_uncertain: "검증 판정 불확실",
    semantic_conditions_not_met: "의미 조건 미충족", tool_not_permitted: "허용되지 않은 도구",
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

  const OBJECTIVE = { open: "미착수", partially_covered: "일부 확보", covered: "Coverage 확보", met: "목표 달성", abandoned: "포기" };
  const list = (items, fn) => (items && items.length ? items.map(fn).join("") : `<tr>${cell("—")}</tr>`);
  const section = (title, body) => `<h4 class="mt-4 mb-1 text-sm font-medium">${title}</h4>${body}`;
  const money = (v) => (v == null ? "—" : `$${esc(v)}`);
  const modelUse = (a) => (a.model === false ? "없음(결정론적)" : `${esc(a.model === true ? "" : a.model + " · ")}${esc(a.calls ?? 0)}회`);
  const extra = (view) => {
    const agents = view.agents
      ? `<table class="w-full text-sm"><thead>${head(["역할", "구현", "모델 호출", "토큰", "비용"])}</thead><tbody>${Object.entries(view.agents).map(([name, a]) => `<tr>${cell(esc(name))}${cell(esc(a.component || "—"))}${cell(modelUse(a))}${cell(esc(a.total_tokens ?? "—"))}${cell(money(a.cost_usd))}</tr>`).join("")}</tbody></table>
      <p class="mt-1 text-xs text-muted-foreground">Pentest는 ActionBoundary를 통해 대상에 접근하는 실행기이며 모델은 실행 전 제약 검토에만 씁니다. 검증은 규칙으로 판정되면 모델을 호출하지 않습니다.</p>`
      : "";
    const objectives = `<table class="w-full text-sm"><thead>${head(["목표", "상태", "확보/필요", "남은 공백", "관련 Intent", "검증된 증적"])}</thead><tbody>${list(view.objectives, (o) => `<tr>${cell(esc(o.text || o.objective_id))}${cell(esc(OBJECTIVE[o.status] || o.status))}${cell(`${(o.coverage || []).filter((c) => c.state === "covered").length}/${(o.coverage || []).length}`)}${cell(esc((o.gaps || []).join(", ") || "—"))}${cell(esc((o.intents || []).join(", ") || "—"))}${cell((o.evidence_refs || []).length)}</tr>`)}</tbody></table>`;
    const scheduling = `<table class="w-full text-sm"><thead>${head(["Intent", "Worker", "점수", "선택 근거", "후보", "제외"])}</thead><tbody>${list(view.scheduling, (d) => `<tr>${cell(esc(d.intent_id || "—"))}${cell(esc(d.worker || "—"))}${cell(esc(Number(d.score).toFixed(1)))}${cell(esc(d.rationale || "—"))}${cell(d.considered)}${cell(esc((d.skipped || []).map((x) => label(String(x.reason || "").split(":")[0])).join(", ") || "—"))}</tr>`)}</tbody></table>`;
    const r = view.resources || {};
    const resources = `<p class="text-sm">사용 중: ${esc((r.leases || []).map((l) => `${l.resource}(${l.intent_id || "?"}${l.state === "unknown" ? " · 상태 불명, 운영자 확인 필요" : ""})`).join(", ") || "없음")}</p><p class="text-sm">대기: ${esc((r.waiting || []).map((w) => `${w.intent_id} → ${w.reason}`).join(", ") || "없음")}</p>`;
    const v = view.verification || {};
    const verification = `<table class="w-full text-sm"><thead>${head(["Intent", "판정", "부족한 증적", "검증 한계", "추가 검증 요청"])}</thead><tbody>${list(v.judgements, (j) => `<tr>${cell(esc(j.intent_ref || j.intent_id))}${cell(esc(`${j.verdict || "—"} · ${label(j.reason)}`))}${cell(esc((j.missing_evidence || []).join(", ") || "—"))}${cell(esc((j.verification_limits || []).join(" / ") || "—"))}${cell(esc((j.request_more || []).map((x) => `${x.kind} ${x.method || ""} ${x.url || ""}`).join(", ") || "—"))}</tr>`)}</tbody></table><p class="mt-1 text-xs text-muted-foreground">추가 검증 요청 처리: ${esc((v.followups || []).map((f) => `${f.intent_id}: ${(f.admitted || []).length ? "승인되어 Intent 생성" : f.rejected || "재계획 요청"}`).join(" · ") || "없음")}</p>`;
    const events = (view.progress?.events || []).map((e) => (e.event === "replan_requested" ? "새 관측·Coverage·증적 없음 → 제한적 재계획 요청" : e.event === "stalled" ? `재계획 후에도 진전 없음 → 종료${e.ever_progressed ? "(부분 완료)" : ""}` : e.event));
    return `${section("역할별 실행", agents)}${section("목표와 Coverage", objectives)}${section("Scheduler 선택 근거", scheduling)}${section("공유 자원", resources)}${section("독립 검증 결과", verification)}${section("진행 정체와 재계획", `<p class="text-sm">${esc(events.join(" · ") || "정체 없음")}</p>`)}`;
  };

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
      <p class="mt-2 text-sm">종료 사유: <strong>${t ? esc(label(t.reason)) : "실행 중"}</strong>${t?.outcome === "partial_complete" ? " (목표 완료 아님)" : ""}${t?.error ? ` · ${esc(t.error)}` : ""}${t && t.goal_met === false ? " · 목표 미달성" : ""}</p>
      <table class="mt-3 w-full text-sm"><thead>${head(["Worker", "현재 Intent", "배정 Intent", "관측"])}</thead><tbody>${workers || `<tr>${cell("—")}${cell("")}${cell("")}${cell("")}</tr>`}</tbody></table>
      <table class="mt-3 w-full text-sm"><thead>${head(["Intent", "Worker", "상태", "선행", "시작", "종료", "독립 완료 검증", "관측"])}</thead><tbody>${intents}</tbody></table>
      <p class="mt-3 text-xs text-muted-foreground">토큰: ${agents || "기록 없음"}${usage.cost_usd != null ? ` · 비용 $${esc(usage.cost_usd)}${usage.cost_complete ? "" : " (일부 미집계)"}` : ""}. ${esc(usage.per_worker_note || "")}</p>
      ${extra(view)}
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
