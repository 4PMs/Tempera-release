// Shows what the Run's scheduler actually did, from /api/runs/{id}/orchestration (stored data only; nothing estimated).
(() => {
  "use strict";
  const POLL_MS = 2500;
  let runId = null, panel = null, timer = null, lastHtml = "", busy = false, last = 0;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const route = () => { const m = /^\/analysis\/([^/]+)\/flow\/?$/.exec(window.location?.pathname ?? ""); return m ? decodeURIComponent(m[1]) : null; };
  const STATE = { open: "대기", running: "실행 중", done: "완료", blocked: "완료 거부/차단", stopped: "중지", exhausted: "시간 소진", handed_off: "이관" };
  const REASON = {
    goal_completed: "목표 완료", partial_complete: "부분 완료(일부 Coverage 확보 후 진전 없음)", no_executable_intent: "실행 가능한 작업 없음(목표 미완료)", stalled: "진행 정체",
    step_limit: "단계 한도", safety_step_limit: "안전 단계 한도", time_limit: "시간 제한", token_budget_exhausted: "토큰 예산 소진",
    policy_blocked: "정책 제한", operator_paused: "운영자 일시 중지", operator_stopped: "운영자 중지", execution_failed: "실행 실패",
    completion_conditions_not_met: "완료 조건 미충족", worker_claim_without_output: "Worker가 완료를 주장했지만 산출이 없음",
    resource_conflict: "공유 자원 사용 중", roe_blocked: "RoE 범위 밖", verification_uncertain: "검증 판정 불확실",
    semantic_conditions_not_met: "의미 조건 미충족", tool_not_permitted: "허용되지 않은 도구",
    no_observation_for_this_intent: "이 Intent의 관측 없음", dependency_not_completed: "선행 Intent 미완료", dependency_failed: "선행 Intent 실패",
    observation_unavailable: "관측을 얻지 못함", superseded_by_steer: "새 지시로 대체됨", approval_required: "사람 승인 필요",
    approval_request_failed: "승인 요청 실패", deadline_exceeded: "시간 초과", global_step_budget_exhausted: "전체 단계 한도",
    workflow_step_limit_reached: "작업 단계 한도", request_budget_exhausted: "요청 한도 소진", request_budget_stopped: "요청 한도로 중지",
    request_failed: "요청 실패", login_form_unusable: "로그인 양식을 쓸 수 없음", login_profile_unusable: "로그인 프로필을 쓸 수 없음",
    principal_verification_unusable: "계정 확인 불가", roe_quote_mismatch: "RoE 근거 불일치", missing_verified_artifacts: "검증된 산출물 없음",
    no_approved_artifacts: "승인된 산출물 없음", action_cancelled: "행동 취소됨", execution_error: "실행 오류", pending: "대기", running: "실행 중",
    unsupported_review_kind: "지원하지 않는 검토 유형", detail_reference_not_found: "참조한 상세 없음", filter_internal_error: "필터 내부 오류",
    goal_unmet: "목표 미달", interrupted: "중단됨", startup_failed: "시작 실패",
  };
  // Where a Run ended, in the five words the operator thinks in. Anything else keeps its own label.
  const OUTCOME = {
    goal_completed: ["목표 달성", "ok"], partial_complete: ["부분 달성", "warn"],
    policy_blocked: ["정책상 종료", "bad"], roe_blocked: ["정책상 종료", "bad"], tool_not_permitted: ["정책상 종료", "bad"],
    stalled: ["정체 감지", "warn"], no_executable_intent: ["실행 가능한 작업 없음", "warn"],
    execution_failed: ["Runtime 오류", "bad"], execution_error: ["Runtime 오류", "bad"], startup_failed: ["Runtime 오류", "bad"],
    token_budget_exhausted: ["토큰 예산 소진", "warn"], time_limit: ["시간 제한", "warn"], step_limit: ["단계 한도", "warn"],
    safety_step_limit: ["단계 한도", "warn"], operator_stopped: ["운영자 중단", "none"], operator_paused: ["일시정지", "none"],
  };
  const NOTE = {
    "constraint self-check only": "실행 전 제약 확인에만 사용", "only for free-text conditions, when enabled": "자유 서술 조건에만, 켜져 있을 때",
  };
  const TRUST = { none: "없음", self_reported: "Agent 주장", observed: "관측", independent: "독립 증적", sealed: "봉인된 증적" };
  const VERDICT = { verified: "검증됨", refuted: "반박됨", contradicted: "모순", insufficient: "증적 부족", inconclusive: "판정 불가", pass: "통과", fail: "미충족" };
  const label = (v) => (v ? (REASON[v] || String(v).replace(/_/g, " ")) : "—");
  const time = (v) => (v ? String(v).replace("T", " ").replace(/\+00:00$/, "Z") : "—");
  const cell = (v) => `<td class="px-2 py-1 align-top">${v}</td>`;
  const head = (cols) => `<tr>${cols.map((c) => `<th class="px-2 py-1 text-left text-xs font-medium text-muted-foreground">${c}</th>`).join("")}</tr>`;

  const completion = (c) => {
    if (!c) return "—";
    const unmet = (c.unmet || []).map(esc).join(", ");
    return `${c.complete ? "충족" : "거부"} · ${esc(label(c.reason))}${c.trust && c.trust !== "none" ? ` · 증적 수준 ${esc(TRUST[c.trust] || c.trust)}` : ""}${unmet ? `<br><span class="text-xs text-muted-foreground">${unmet}</span>` : ""}`;
  };
  const execution = (i) => i.state === "open" && i.waiting_on?.length
    ? `대기 (선행: ${i.waiting_on.map(esc).join(", ")})` : esc(STATE[i.state] || i.state) + (i.status_reason ? ` · ${esc(label(i.status_reason))}` : "");

  const OBJECTIVE = { open: "미착수", partially_covered: "일부 확보", covered: "Coverage 확보", met: "목표 달성", abandoned: "포기" };
  const list = (items, fn) => (items && items.length ? items.map(fn).join("") : `<tr>${cell("—")}</tr>`);
  const block = (key, title, body) => `<details data-key="${key}" style="margin-top:12px"><summary style="cursor:pointer;font-size:13px;font-weight:500">${title}</summary>${body}</details>`;
  const section = (title, body) => block(`s-${title}`, title, body);
  const money = (v) => (v == null ? "—" : `$${esc(v)}`);
  const modelUse = (a) => (a.model === false ? "없음(결정론적)" : `${esc(a.model === true ? "" : (NOTE[a.model] || a.model) + " · ")}${esc(a.calls ?? 0)}회`);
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
    const verification = `<table class="w-full text-sm"><thead>${head(["Intent", "판정", "부족한 증적", "검증 한계", "추가 검증 요청"])}</thead><tbody>${list(v.judgements, (j) => `<tr>${cell(esc(j.intent_ref || j.intent_id))}${cell(esc(`${VERDICT[j.verdict] || j.verdict || "—"} · ${label(j.reason)}`))}${cell(esc((j.missing_evidence || []).join(", ") || "—"))}${cell(esc((j.verification_limits || []).join(" / ") || "—"))}${cell(esc((j.request_more || []).map((x) => `${x.kind} ${x.method || ""} ${x.url || ""}`).join(", ") || "—"))}</tr>`)}</tbody></table><p class="mt-1 text-xs text-muted-foreground">추가 검증 요청 처리: ${esc((v.followups || []).map((f) => `${f.intent_id}: ${(f.admitted || []).length ? "승인되어 Intent 생성" : f.rejected || "재계획 요청"}`).join(" · ") || "없음")}</p>`;
    const events = (view.progress?.events || []).map((e) => (e.event === "replan_requested" ? "새 관측·Coverage·증적 없음 → 제한적 재계획 요청" : e.event === "stalled" ? `재계획 후에도 진전 없음 → 종료${e.ever_progressed ? "(부분 완료)" : ""}` : e.event));
    return `${section("역할별 실행", agents)}${section("목표와 Coverage", objectives)}${section("Scheduler 선택 근거", scheduling)}${section("공유 자원", resources)}${section("독립 검증 결과", verification)}${section("진행 정체와 재계획", `<p class="text-sm">${esc(events.join(" · ") || "정체 없음")}</p>`)}`;
  };

  // What the scheduler did, in one line: also used by the live Run page, so the two never disagree.
  const ENDED = { stopped: ["운영자 중단", "none"], completed: ["완료", "ok"], failed: ["실패", "bad"] };
  const outcomeOf = (t, status) => {
    if (status === "paused") return ["일시정지 중", "none"];
    // The scheduler keeps operator_paused as its last state when the operator then ended the Run, so the Run's state decides.
    if (t && t.reason === "operator_paused" && ENDED[status]) return ENDED[status];
    if (t) return OUTCOME[t.reason] || [label(t.reason), "none"];
    return ENDED[status] || ["실행 중", "none"];
  };
  const coverageOf = (view) => {
    let covered = 0, total = 0;
    for (const o of view.objectives || []) for (const c of o.coverage || []) { total += 1; if (c.state === "covered") covered += 1; }
    return [covered, total];
  };
  const tokensOf = (view) => {
    const usage = view.model_usage || {};
    const sum = Object.values(usage.by_agent || {}).reduce((n, v) => n + (Number(v.total_tokens) || 0), 0);
    return sum || Number(usage.total_tokens) || null;
  };
  const num = (v) => (v == null ? "—" : Number(v).toLocaleString("ko-KR"));
  const MARK = { ok: "var(--foreground)", warn: "var(--muted-foreground)", bad: "var(--foreground)", none: "var(--muted-foreground)" };
  const summaryLine = (view) => {
    const [label_, tone] = outcomeOf(view.termination, view._status);
    const [covered, total] = coverageOf(view);
    const tokens = tokensOf(view);
    const usage = view.model_usage || {};
    const ledger = usage.budget_state;
    const active = (view.workers || []).filter((w) => w.current_intent).length;
    const dot = `<span aria-hidden="true" style="display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:${tone === "none" || tone === "warn" ? "transparent" : MARK[tone]};border:1.5px solid ${MARK[tone]}"></span>`;
    const sep = `<span aria-hidden="true" style="color:var(--muted-foreground)">·</span>`;
    // The Agent refuses a model call whose reserved size (the request's size plus an output allowance) does not fit what is left, so a Run
    // can end on its budget before the budget is spent. The reserved size is not recorded: it is not shown, only that this is what happened.
    const reserved = ledger?.exhausted && Number.isInteger(ledger.used) && Number.isInteger(ledger.configured) && ledger.used < ledger.configured
      ? `<span style="color:var(--muted-foreground)" title="모델 호출 전에 예약하는 양(요청 크기와 출력 여유)이 남은 예산 ${esc(num(ledger.remaining))}을 넘어 호출하지 않고 종료했습니다. 예약량은 기록되지 않습니다">남은 예산이 다음 호출 예약량보다 작음</span>` : "";
    const cost = usage.cost_usd == null ? "비용 측정되지 않음" : `비용 $${esc(usage.cost_usd)}${usage.cost_complete ? "" : " (일부 호출만)"}`;
    return [`<span style="color:var(--muted-foreground)">실행 구성</span>`,
      `<span>${active ? `Worker 실행 중 ${active}/${esc(view.worker_count ?? view.workers.length)}` : `Worker ${esc(view.worker_count ?? view.workers.length)}개`}</span>`,
      `<span>${dot}${esc(label_)}</span>`,
      `<span>${total ? `Coverage ${covered}/${total}` : "Coverage 항목 없음"}</span>`,
      `<span>토큰 ${esc(num(tokens))}${view._budget ? ` / ${esc(num(view._budget))}` : ""}</span>${reserved ? sep + reserved : ""}`,
      `<span style="color:var(--muted-foreground)">${cost}</span>`].join(sep);
  };

  const render = (view) => {
    if (!view.available) return `<div style="padding:12px 16px;font-size:13px;color:var(--muted-foreground)">실행 구성: 저장된 작업 데이터가 아직 없습니다.</div>`;
    const t = view.termination;
    const workers = view.workers.map((w) => `<tr>${cell(esc(w.worker))}${cell(esc(w.current_intent || "—"))}${cell(w.intents.length)}${cell(w.observations)}</tr>`).join("");
    const intents = view.intents.map((i) => `<tr>${cell(esc(i.intent_id))}${cell(esc(i.worker || "—"))}${cell(execution(i))}${cell(esc((i.depends_on || []).join(", ") || "—"))}${cell(time(i.started_at))}${cell(time(i.ended_at))}${cell(completion(i.completion))}${cell((i.observation_ids || []).length)}</tr>`).join("");
    const fv = view.finding_verification;
    const usage = view.model_usage || {};
    const agents = Object.entries(usage.by_agent || {}).map(([k, v]) => `${esc(k)} ${esc(v.total_tokens == null ? "측정 안 됨" : num(v.total_tokens))}`).join(" · ");
    const ended = t ? `<p class="m-0 text-sm">종료 사유: <strong>${esc(label(t.reason))}</strong>${t.outcome === "partial_complete" ? " (목표 완료 아님)" : ""}${t.error ? ` · ${esc(t.error)}` : ""}${t.goal_met === false ? " · 목표 미달성" : ""}</p>` : "";
    const detail = `${ended}
      ${block("workers", "Worker와 Intent", `<table class="mt-2 w-full text-sm"><thead>${head(["Worker", "현재 Intent", "배정 Intent", "관측"])}</thead><tbody>${workers || `<tr>${cell("—")}${cell("")}${cell("")}${cell("")}</tr>`}</tbody></table>
        <table class="mt-3 w-full text-sm"><thead>${head(["Intent", "Worker", "상태", "선행", "시작", "종료", "독립 완료 검증", "관측"])}</thead><tbody>${intents}</tbody></table>`)}
      <p class="mt-3 text-xs text-muted-foreground">토큰: ${agents || "기록 없음"}${usage.cost_usd != null ? ` · 비용 $${esc(usage.cost_usd)}${usage.cost_complete ? "" : " (일부 미집계)"}` : ""}. Worker는 도구를 호출하고, 토큰과 비용은 역할별로 집계합니다.</p>
      ${extra(view)}
      <p class="mt-1 text-xs text-muted-foreground">Finding 검증(참고용): ${fv ? esc((fv.results || []).map((r) => VERDICT[r.verdict] || r.verdict || "오류").join(", ") || "결과 없음") : "이 Run에서는 실행되지 않음"} — Intent 완료 검증과 별개입니다.</p>`;
    // 72px on the right keeps the toggle clear of the floating chat button
    return `<details data-key="panel" style="padding:0 72px 0 16px"><summary style="cursor:pointer;display:flex;flex-wrap:wrap;gap:4px 8px;align-items:center;min-height:40px;font-size:13px;list-style:none;font-variant-numeric:tabular-nums">${summaryLine(view)}<span style="margin-left:auto;color:var(--muted-foreground)">상세 보기</span></summary><div style="padding:4px 0 16px">${detail}</div></details>`;
  };

  const mount = (html) => {
    const anchor = document.querySelector('section[aria-label="Run 분석"]');
    if (!anchor) return;
    if (!panel?.isConnected) {
      panel = document.createElement("section");
      panel.dataset.orchestration = "true";
      panel.className = "border-t border-border";
      // The page above is a flex column that shrinks to what is left. A panel that sizes itself to its content would take all
      // of it and squeeze the page (header, tabs) to nothing, so the panel keeps to its own height and scrolls inside.
      panel.style.cssText = "flex:none;max-height:50%;overflow:auto;background:var(--background)";
      anchor.after(panel);
      lastHtml = "";
    }
    if (html === lastHtml) return;
    // Polling replaces the markup: keep what the operator opened, and where they had scrolled.
    const open = new Set([...panel.querySelectorAll("details[open]")].map((d) => d.dataset.key));
    const top = panel.scrollTop;
    panel.innerHTML = html;
    panel.querySelectorAll("details").forEach((d) => { if (open.has(d.dataset.key)) d.open = true; });
    panel.scrollTop = top;
    lastHtml = html;
  };
  const fetchView = async (id) => {
    const get = (path) => fetch(`/api/runs/${encodeURIComponent(id)}/${path}`, { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    const [view, control, usage] = await Promise.all([get("orchestration"), get("control"), get("usage")]);
    if (!view) return null;
    view._status = control?.status || null;
    view._budget = Number.isInteger(usage?.budget) ? usage.budget : null;
    return view;
  };
  const load = async () => {
    if (busy) return;
    busy = true;
    last = Date.now();
    try {
      if (timer) window.clearTimeout?.(timer);
      const next = route();
      if (!next) { panel?.remove(); panel = null; runId = null; lastHtml = ""; return; }
      runId = next;
      try {
        const view = await fetchView(runId);
        if (view) mount(render(view));
      } catch { /* keep the last rendering */ }
      timer = window.setTimeout(load, POLL_MS);
    } finally { busy = false; }
  };
  window.TemperaOrchestration = { label, outcomeOf, coverageOf, tokensOf, num, fetchView, summaryLine, esc };
  new MutationObserver(() => { if (route() && !panel?.isConnected && Date.now() - last > 1000) load(); }).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", load);
  load();
  if (typeof module !== "undefined") module.exports = { render, label, outcomeOf, coverageOf };
})();
