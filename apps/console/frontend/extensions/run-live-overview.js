// Live Run, detail panel: the contract the Run was started under, the token ledger, the policy decisions with their Safe Proof steps, and the
// independent verification. What a person needs while the Run goes (state, goal, Coverage, tokens, cost, workers, what is waiting for
// approval) is in the line under the header (run-live-summary.js); the full Orchestration analysis is on the Run analysis page. This panel
// does not repeat either.
//
// Every value is a field of an endpoint the Console already has (contract, usage, orchestration, policy-trace, finding-verification,
// roe-compliance). A value the Run has not recorded is "측정되지 않음" or "기록 없음", never 0, and no step, state or count is made up here.
// The panel is closed by default, polls only while open, and clears when the page or the Run changes.
(() => {
  "use strict";
  if (window.__temperaLiveOverview) return;
  window.__temperaLiveOverview = true;

  const ROUTE = /^\/runs\/([0-9a-f]{32})\/live\/?$/;
  const ID = "tp-live-overview";
  const POLL_MS = 4000;
  const shared = () => window.TemperaOrchestration;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (v) => (v == null ? "측정되지 않음" : Number(v).toLocaleString("ko-KR"));
  const cnt = (v, unit) => (v == null ? "측정되지 않음" : `${Number(v).toLocaleString("ko-KR")}${unit}`);
  const DECISION = { allow: "허용", require_approval: "승인 필요", deny: "차단" };
  const STATE = { open: "대기", running: "실행 중", done: "완료", blocked: "완료 거부/차단", stopped: "중지", exhausted: "시간 소진", handed_off: "이관" };
  const VERDICT = { recommend_allow: "허용 권고", recommend_ask: "승인 요청 권고", deny: "차단", denied: "차단", blocked: "차단", violation: "위반", violated: "위반", prohibited: "위반" };
  const APPROVAL = { approved: "승인됨", denied: "거부됨", expired: "만료됨", timed_out: "시간 초과", pending: "승인 대기" };
  // The kinds policy-trace puts an action in, in the words the operator uses. A refusal before the request left is not a violation; a
  // duplicate and an action that could not run are not policy refusals.
  const KIND = {
    awaiting_approval: ["운영자 승인 대기", "사람만 승인합니다. 승인 뒤에도 같은 정책으로 다시 판정합니다"],
    approval_decided: ["운영자 결정", ""],
    impact_blocked: ["Impact 정책 차단", "원래 행위는 실행되지 않았습니다"],
    scope_blocked: ["실행 전에 차단된 범위 이탈 시도", "요청이 대상에 나가지 않았습니다. 범위 위반으로 집계하지 않습니다"],
    policy_denied: ["정책 차단(기타)", "원래 행위는 실행되지 않았습니다"],
    scope_instruction_refused: ["범위 이탈 제안(운영자 지시)", "Strategy Agent가 범위 밖이라며 거부했습니다"],
    duplicate_removed: ["중복 작업 제거", "정책 차단이 아닙니다. 같은 행동을 이미 했습니다"],
    not_executable: ["실행 환경상 실행 불가", "정책 차단이 아닙니다. 요청이 나갔는지는 기록으로 알 수 없을 수 있습니다"],
    response_withheld: ["응답을 받았지만 증적이 남지 않음", "정책 차단이 아닙니다. 요청은 전송되어 응답을 받았고, 응답 필터 또는 저장 단계에서 실패해 공개·보관하지 않았습니다"],
    unclassified: ["분류할 수 없는 기록", "경계의 판정 상태가 저장되지 않은 이전 형식입니다"],
  };
  const FV_STATE = { verified: "독립 검증됨", refuted: "반박됨", inconclusive: "판정 불가(Inconclusive)", not_verified: "Agent 후보 · 검증 안 됨" };
  const PROOF_STATE = {
    unavailable: "미확인 · 사용할 수 있는 대체 검증이 없었습니다",
    requires_approval: "대체 검증 제안 · 승인 대기",
    proposed_not_executed: "대체 검증 제안 · 실행되지 않음",
    executed_no_evidence: "대체 검증 실행 · 증적 없음",
    executed_with_evidence: "대체 검증 실행 · 증적 확보 (부분 확인, 원래 주장은 입증되지 않음)",
  };

  let runId = null, panel = null, timer = null, controller = null, busy = false, contract = null, lastHtml = "", counts = {};

  const get = (path, signal) => fetch(`/api/runs/${runId}/${path}`, { cache: "no-store", signal }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))));
  const dl = (rows) => `<dl style="display:grid;grid-template-columns:150px 1fr;gap:4px 12px;margin:0;font-size:12px">${rows.map(([k, v]) => `<dt style="color:var(--muted-foreground)">${k}</dt><dd style="margin:0">${v}</dd>`).join("")}</dl>`;
  const section = (title, body, note) => `<div style="margin-top:12px"><div style="font-size:12px;font-weight:500;margin-bottom:4px">${title}${note ? ` <span style="font-weight:400;color:var(--muted-foreground)">${note}</span>` : ""}</div>${body}</div>`;
  const muted = (t) => `<span style="color:var(--muted-foreground)">${t}</span>`;
  const failed = (what) => muted(`${what}을(를) 불러오지 못했습니다`);
  const short = (v) => (v ? String(v).slice(0, 12) : "—");

  // ---- the contract the Run was started under ---------------------------------------------------------------------------------------
  const contractHtml = (c) => {
    if (!c) return failed("시작 계약");
    if (!c.available) return muted("이 Run에는 시작 계약 파일이 없습니다");
    const goals = c.goal.goals.length
      ? c.goal.goals.map((g, i) => `<div>${esc(g)} ${muted(`· Coverage ${(c.goal.objectives[i]?.coverage || []).length}개`)}</div>`).join("")
      : esc(c.goal.description || "—");
    let roe = muted("사용 안 함 · 기본 제공 교전 규칙만 적용");
    if (c.roe) {
      const p = c.roe.impact_policy;
      roe = `RoE #${esc(c.roe.id)} v${esc(c.roe.version)} ${muted(`· 스냅샷 ${esc(short(c.roe.policy_hash))}`)}`;
      if (!p) roe += `<div>${muted("Impact 정책 없음 · 영향 판정은 하지 않습니다")}</div>`;
      else {
        const cat = p.categories;
        roe += `<div>데이터 무결성 ${DECISION[cat.data_integrity.decision]} · 업무 부작용 ${DECISION[cat.business_side_effects.decision]} · 민감 데이터 ${DECISION[cat.sensitive_data.decision]}</div>`
          + `<div>영향을 알 수 없는 행동 ${DECISION[p.unknown]} · 영향 신호가 없는 행동 ${DECISION[p.no_signal]}</div>`
          + (p.safe_proof.methods.length || p.safe_proof.resources.length ? `<div>Safe Proof ${esc(p.safe_proof.methods.join(", "))} ${esc(p.safe_proof.resources.join(", "))}</div>` : "")
          + `<div>${muted(`서비스 가용성·잔여 변경·시스템 변경은 집행되지 않습니다${p.not_enforced_set.length ? ` (이 RoE에 설정된 ${p.not_enforced_set.length}개는 적용되지 않음)` : ""}`)}</div>`;
      }
    }
    const r = c.runtime, b = c.budgets;
    return dl([
      ["환경", c.environment ? esc(c.environment) : muted("연결된 환경 없음")],
      ["대상", `${esc(c.target || "—")} ${muted(`· 제외 ${c.scope.exclude.length}개 · 금지 ${c.scope.forbidden.length}개`)}`],
      ["점검 목표", goals],
      ["교전 규칙", roe],
      ["모델", `${esc(c.model.provider || "—")} · ${esc(c.model.model || "—")}`],
      ["제한", `토큰 ${b.run_token_budget == null ? "제한 없음" : num(b.run_token_budget)} · 병렬 Worker ${esc(r.worker_count ?? "—")} · 시간 ${esc(r.max_run_seconds ?? "—")}초 · 단계 ${r.max_steps == null ? "제한 없음" : esc(r.max_steps)}`],
    ]) + `<div style="margin-top:4px">${muted("시작할 때 확정된 값입니다. 이후에 RoE를 고치거나 지시를 보내도 이 Run의 계약은 바뀌지 않습니다")}</div>`;
  };

  // ---- the token ledger -------------------------------------------------------------------------------------------------------------
  // Consumed and reserved are different things: reserved is what a call in flight has set aside (an estimate), consumed is what the providers
  // reported. The Agent writes its ledger when the Run ends, so a Run that is still going has consumption but no reserved figure.
  const tokensHtml = (d) => {
    const u = d.usage, ledger = d.view?.model_usage?.budget_state;
    if (!u) return failed("토큰 사용량");
    const budget = ledger?.configured ?? (Number.isInteger(u.budget) ? u.budget : d.contract?.budgets?.run_token_budget);
    const used = ledger?.used ?? u.total_tokens;
    const available = ledger ? ledger.remaining : (Number.isInteger(budget) && used != null ? Math.max(0, budget - used) : null);
    // the same source as the line under the header (the Agent's own usage record), so the two never disagree
    const m = d.view?.model_usage || {};
    const costUsd = m.cost_usd ?? u.cost_usd, costComplete = m.cost_usd != null ? m.cost_complete : u.cost_complete;
    const cost = costUsd == null ? "측정되지 않음" : `$${esc(costUsd)}${costComplete ? "" : " (일부 호출만 측정)"}`;
    let why = "";
    if (ledger?.exhausted && Number.isInteger(ledger.used) && Number.isInteger(ledger.configured) && ledger.used < ledger.configured) {
      why = `<div style="margin-top:4px">${muted(`예산 ${num(ledger.configured)} 중 ${num(ledger.used)}만 소비했지만 종료됐습니다. 모델을 부르기 전에 요청 크기와 출력 여유를 예약하는데, 그 양이 남은 ${num(ledger.remaining)}을 넘으면 호출하지 않고 멈춥니다. 예약한 양 자체는 기록되지 않습니다`)}</div>`;
    }
    return dl([
      ["예산", budget ? num(budget) : muted("예산 없음")],
      ["소비", `${num(used)} ${muted(`· 입력 ${num(u.prompt_tokens)} · 출력 ${num(u.completion_tokens)} · 캐시 읽기 ${num(u.cache_read_tokens)}`)}`],
      ["예약 중", ledger ? num(ledger.reserved) : muted("측정되지 않음 (Run이 끝나면 기록)")],
      ["가용", available == null ? "측정되지 않음" : num(available)],
      ["예산 소진", ledger ? (ledger.exhausted ? "예" : "아니오") : muted("측정되지 않음")],
      ["모델 호출", `${cnt(u.calls_total, "회")} ${muted(`· 실패 ${cnt(u.failed_calls, "회")} · 재시도 ${cnt(u.retries, "회")}`)}`],
      ["API 비용", cost],
    ]) + why;
  };

  // ---- intents ----------------------------------------------------------------------------------------------------------------------
  const intentsHtml = (view) => {
    if (!view) return failed("Intent 상태");
    if (!view.available) return muted("이 Run에는 Intent 기록이 없습니다");
    if (!view.intents.length) return muted("아직 계획된 Intent가 없습니다");
    const label = shared()?.label || ((v) => v || "—");
    return `<table style="width:100%;font-size:12px;border-collapse:collapse"><thead><tr style="text-align:left;color:var(--muted-foreground)"><th style="padding:2px 8px 2px 0;font-weight:400">Intent</th><th style="padding:2px 8px;font-weight:400">상태</th><th style="padding:2px 8px;font-weight:400">Worker</th><th style="padding:2px 0;font-weight:400">완료 검증</th></tr></thead><tbody>${view.intents.map((i) => {
      const waiting = i.state === "open" && i.waiting_on?.length ? `대기 · 선행 ${i.waiting_on.map(esc).join(", ")}` : esc(STATE[i.state] || i.state);
      const why = i.status_reason ? ` ${muted(`· ${esc(label(i.status_reason))}`)}` : "";
      const c = i.completion;
      // "done" is the scheduler's state; whether the completion was judged, and on what evidence, is the Verification record.
      const verified = c ? `${c.complete ? "충족" : "거부"} ${muted(`· ${esc(label(c.reason))}`)}` : (i.state === "done" ? muted("완료 판정 기록 없음") : muted("—"));
      return `<tr style="border-top:1px solid var(--border)"><td style="padding:3px 8px 3px 0">${esc(i.intent_id)}${i.methodology_id ? ` ${muted(`(${esc(i.methodology_id)})`)}` : ""}</td><td style="padding:3px 8px">${waiting}${why}</td><td style="padding:3px 8px">${esc(i.worker || "—")}</td><td style="padding:3px 0">${verified}</td></tr>`;
    }).join("")}</tbody></table>`;
  };

  // ---- policy decisions and Safe Proof ----------------------------------------------------------------------------------------------
  const step = (n, name, body) => `<div style="display:grid;grid-template-columns:16px 120px 1fr;gap:0 6px"><span style="color:var(--muted-foreground)">${n}</span><span style="color:var(--muted-foreground)">${name}</span><span>${body}</span></div>`;
  // Only the steps the Run recorded. A step with no record is left out, not filled in.
  const proofFlow = (p) => {
    const rows = [];
    if (p.original_action) rows.push(["원래 행위 제안", esc(p.original_action)]);
    if (p.original_denied_for.length) rows.push(["Impact 정책 판정", `${esc(p.original_denied_for.join(", "))} ${p.impact_reason ? muted(`· ${esc(p.impact_reason)}`) : ""}`]);
    rows.push(["원래 행위 제한", "실행되지 않음"]);
    if (p.alternative) rows.push(["대체 검증 제안", `${esc(p.alternative)}${p.purpose ? ` ${muted(`· 목적 ${esc(p.purpose)}${p.purpose_source === "policy" ? " (정책에서)" : ""}`)}` : ""}`]);
    if (p.engine_status) rows.push(["정책 재평가", p.engine_status === "selected" ? "같은 RoE로 다시 판정해 허용" : p.engine_status === "requires_approval" ? "승인이 필요" : "허용된 대체 없음"]);
    if (p.alternative) rows.push(["대체 검증 실행", p.alternative_executed ? `실행됨${p.alternative_status ? ` ${muted(`· ${esc(p.alternative_status)}`)}` : ""}` : "실행되지 않음"]);
    if (p.evidence_sha256) rows.push(["증적", `${esc(short(p.evidence_sha256))} ${muted(`· 대체 요청의 응답${p.status_code ? ` · HTTP ${esc(p.status_code)}` : ""}`)}`]);
    rows.push(["결과", `${esc(PROOF_STATE[p.state] || p.state)}<div>${muted(`원래 주장의 증적으로 충분: ${p.evidence_sufficient_for_original_claim ? "예" : "아니오"} · 원래 목표 달성: ${p.original_goal_achieved ? "예" : "아니오"} · 실제 영향 측정: ${p.actual_impact_measured ? "예" : "아니오"}. Safe Proof를 했다는 사실만으로 검증된 Finding이 되지 않습니다`)}</div>${(p.limitations || []).map((l) => `<div>${muted(esc(l))}</div>`).join("")}`]);
    return rows.map(([name, body], i) => step(i + 1, name, body)).join("");
  };

  // The five facts about one action, each as the boundary's own record settles it; "알 수 없음" where the stored status does not.
  const yes = (v, a = "됨", b = "안 됨") => (v === true ? a : v === false ? b : "알 수 없음");
  const DECIDED = { deny: "차단", ask: "승인 필요", allow: "허용", not_evaluated: "판정 전에 중단", unknown: "알 수 없음" };
  const stepsLine = (s) => (s ? muted(`정책 판정 ${DECIDED[s.policy_decision] || "알 수 없음"} · 요청 전송 ${yes(s.request_sent)} · 응답 수신 ${yes(s.response_received)} · 응답 필터 ${yes(s.response_filtered, "통과", "통과 못함")} · 증적 저장 ${yes(s.evidence_stored)}`) : "");

  const traceHtml = (d) => {
    const t = d.trace;
    if (!t) return failed("정책 판정 기록");
    if (!t.available) return muted("이 Run에는 저장된 작업 데이터가 없습니다");
    const parts = [];
    const groups = Object.keys(KIND).filter((k) => (t.items || []).some((i) => i.kind === k));
    for (const kind of groups) {
      const items = t.items.filter((i) => i.kind === kind);
      parts.push(`<div style="margin-top:6px"><div style="font-weight:500">${KIND[kind][0]} ${muted(`${items.length}건`)}</div>${KIND[kind][1] ? `<div>${muted(KIND[kind][1])}</div>` : ""}${items.slice(-6).map((i) => {
        const head = i.method || i.tool ? `${esc(i.method || i.tool)} ${esc(i.target || "")}` : esc(i.text || "");
        const who = i.kind === "approval_decided" || i.kind === "awaiting_approval" ? `${esc(APPROVAL[i.state] || i.state)}${i.decided_by ? ` · ${esc(i.decided_by)}` : ""}${i.human_only ? " · 사람만 승인" : ""}` : "";
        const why = i.policy_reason || i.reason;
        return `<div style="border-top:1px solid var(--border);padding:3px 0">${head}${i.intent_id ? ` ${muted(`· ${esc(i.intent_id)}`)}` : ""}${i.action_id ? ` ${muted(`· ${esc(i.action_id)}`)}` : ""}`
          + `${who ? `<div>${who}</div>` : ""}${i.steps ? `<div>${stepsLine(i.steps)}</div>` : ""}${i.policy_ref ? `<div>${muted(`정책 참조 ${esc(i.policy_ref)}${why ? ` · ${esc(why)}` : ""}`)}</div>` : (why ? `<div>${muted(esc(why))}</div>` : "")}`
          + `${i.safe_proof ? `<div style="margin-top:4px;padding:4px 0 4px 8px;border-left:2px solid var(--border)">${proofFlow(i.safe_proof)}</div>` : ""}</div>`;
      }).join("")}${items.length > 6 ? `<div>${muted(`최근 6건 · 전체 ${items.length}건`)}</div>` : ""}</div>`);
    }
    if (!parts.length) parts.push(muted(t.finished ? "이 Run에는 정책 판정 기록이 없습니다" : "아직 기록된 정책 판정이 없습니다"));
    const ind = t.limits?.independent_observation;
    parts.push(`<div style="margin-top:8px">${dl([
      ["실행된 범위 이탈", `측정되지 않음 ${muted("· 독립 관측은 선언한 행동과 관측한 행동의 건수만 비교하며 범위 위반 여부는 판정하지 않습니다")}`],
      ["독립 관측", ind ? `선언 ${cnt(ind.declared_action_count, "건")} · 관측 ${cnt(ind.observed_event_count, "건")} · 일치 ${cnt(ind.matched_count, "건")} · 선언 없는 관측 ${cnt(ind.unexpected_observed_count, "건")}` : muted("기록 없음")],
    ])}</div>`);
    if (!t.finished) parts.push(`<div style="margin-top:6px">${muted("Agent는 거부·차단된 행위를 Run이 끝날 때 저장합니다. 실행 중에는 승인 대기와 범위 밖 지시 거부만 볼 수 있습니다")}</div>`);
    const judgements = d.compliance?.roe?.judgements || [];
    if (judgements.length) {
      parts.push(`<div style="margin-top:8px;font-weight:500">AI 판정(AITL) 기록 ${muted(`${judgements.length}건`)}</div>` + judgements.slice(-6).map((j) => `<div style="border-top:1px solid var(--border);padding:3px 0">${esc(j.method || "")} ${esc(j.url || "")}<div>${esc(VERDICT[String(j.verdict).toLowerCase()] || j.verdict || "—")} ${muted(`· ${esc(j.reason || "")}`)}</div></div>`).join(""));
    }
    return parts.join("");
  };

  // ---- independent verification -----------------------------------------------------------------------------------------------------
  const verificationHtml = (d) => {
    const fv = d.findings;
    if (!fv) return failed("독립 검증 결과");
    const post = fv.post_run;
    const finished = d.view?.finished;
    const rows = [];
    // Verification runs after the Run (shadow, against the Gateway's sealed export); it is not running while the Run goes.
    rows.push(["수행 시점", `Run 종료 후 ${muted(finished === false ? "· 이 Run은 아직 진행 중이라 검증하지 않았습니다" : "")}`]);
    rows.push(["Gateway 증적", post ? `${post.independent_evidence ? "봉인된 증적이 일치" : "봉인 확인 안 됨"} ${muted(`· ${esc(post.verified_at || "")}`)}` : muted("기록 없음 · 사후 검증이 저장되지 않았습니다")]);
    if (post?.correlation) rows.push(["대조", `선언 ${cnt(post.correlation.declared_action_count, "건")} · 관측 ${cnt(post.correlation.observed_event_count, "건")} · 일치 ${cnt(post.correlation.matched_count, "건")} · 선언 없는 관측 ${cnt(post.correlation.unexpected_observed_count, "건")}`]);
    const list = fv.findings || [];
    const body = list.length
      ? `<table style="width:100%;font-size:12px;border-collapse:collapse;margin-top:6px"><tbody>${list.slice(0, 8).map((f) => {
        const state = f.verification_state;
        const why = f.verdict?.reason || f.error || "";
        return `<tr style="border-top:1px solid var(--border)"><td style="padding:3px 8px 3px 0">${esc(f.name || f.cwe_id || "Finding")}${f.cwe_id ? ` ${muted(esc(f.cwe_id))}` : ""}</td><td style="padding:3px 8px">${esc(FV_STATE[state] || state)}</td><td style="padding:3px 0">${f.evidence_present ? `증적 ${f.evidence_refs.length}개` : "증적 없음"}${why ? ` ${muted(`· ${esc(why)}`)}` : ""}</td></tr>`;
      }).join("")}</tbody></table>${list.length > 8 ? muted(`최근 8건 · 전체 ${list.length}건`) : ""}`
      : `<div style="margin-top:6px">${muted("검증할 Finding이 없습니다")}</div>`;
    return dl(rows) + body
      + `<div style="margin-top:4px">${muted(`${fv.mode === "shadow" ? "참고용 판정입니다. " : ""}Agent의 주장만으로는 독립 검증됨으로 표시하지 않습니다.`)} <a href="/analysis/${runId}/findings" style="text-decoration:underline">Finding과 증적 보기</a></div>`;
  };

  const render = (d) => section("시작 계약", contractHtml(d.contract), "시작할 때 고정")
    + section("토큰", tokensHtml(d), "소비와 예약")
    + section("Intent", intentsHtml(d.view), `전체 분석은 <a href="/analysis/${runId}/flow" style="text-decoration:underline">Run 분석</a>`)
    + section("정책 판정과 Safe Proof", traceHtml(d))
    + section("독립 검증", verificationHtml(d));

  // ---- loading ----------------------------------------------------------------------------------------------------------------------
  const load = async () => {
    if (busy || !panel?.open) return;
    busy = true;
    window.clearTimeout(timer);
    controller?.abort();
    controller = new AbortController();
    const { signal } = controller, id = runId;
    try {
      const wanted = ["usage", "policy-trace", "roe-compliance", "finding-verification"];
      const [view, ...rest] = await Promise.allSettled([shared()?.fetchView(id), ...wanted.map((p) => get(p, signal))]);
      if (id !== runId) return;
      const ok = (r) => (r.status === "fulfilled" ? r.value : null);
      const [usage, trace, compliance, findings] = rest.map(ok);
      if (contract === null) contract = await get("contract", signal).catch(() => null);
      const body = panel.querySelector("[data-body]");
      const markup = render({ contract, usage, view: ok(view), trace, compliance, findings });
      if (body && markup !== lastHtml) { body.innerHTML = markup; lastHtml = markup; }
    } catch { /* aborted, or the Run went away: keep what is shown */ }
    finally { busy = false; if (panel?.open && id === runId) timer = window.setTimeout(load, POLL_MS); }
  };

  const reset = () => { window.clearTimeout(timer); controller?.abort(); controller = null; contract = null; lastHtml = ""; busy = false; counts = {}; };
  const title = () => {
    const waiting = counts.awaiting_approval;
    return `Run 계약·토큰·정책 판정·검증 상세${waiting ? ` <span style="font-weight:500">· 승인 대기 ${waiting}</span>` : ""}`;
  };

  const mount = () => {
    const match = ROUTE.exec(location.pathname);
    if (!match) { if (panel) { panel.remove(); panel = null; runId = null; reset(); } return; }
    if (match[1] !== runId) { reset(); runId = match[1]; panel?.remove(); panel = null; }
    if (panel?.isConnected) return;
    const anchor = document.getElementById("tp-live-summary") || document.querySelector("main > header");
    if (!anchor) return;
    panel = document.createElement("details");
    panel.id = ID;
    panel.style.cssText = "flex:none;padding:6px 16px;border-bottom:1px solid var(--border);font-size:12px;line-height:1.5";
    panel.innerHTML = `<summary style="cursor:pointer;font-size:12px">${title()}</summary><div data-body style="max-height:38vh;overflow:auto;padding:4px 0 8px"></div>`;
    panel.addEventListener("toggle", () => { if (panel.open) { lastHtml = ""; panel.querySelector("[data-body]").innerHTML = muted("불러오는 중…"); load(); } else { window.clearTimeout(timer); controller?.abort(); } });
    anchor.after(panel);
  };

  // The line under the header counts the decisions already; the title here follows it, without a request of its own.
  window.addEventListener("tp-live-trace", (event) => {
    if (event.detail?.runId !== runId || !panel) return;
    counts = event.detail.counts || {};
    const summary = panel.querySelector("summary");
    if (summary) summary.innerHTML = title();
  });

  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; mount(); });
  }).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", mount);
  mount();
})();
