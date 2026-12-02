// Live Run: the contract the Run was started under, its live state, token use and the policy decisions made on its actions.
//
// Everything comes from endpoints the Console already has (GET /api/runs/{id}/contract, summary, usage, control, orchestration,
// agent-events, roe-compliance, finding-verification). A value the Run has not recorded is shown as "측정되지 않음" or "기록 없음", never as 0,
// and nothing is estimated. The contract (what the Run was admitted under) is shown apart from the live state, so a policy edited later
// or an instruction sent in the middle is not mistaken for it. The panel is closed by default; it polls only while it is open and stops
// when the page or the Run changes.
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
  // a count with its unit; a value that was not recorded has no unit
  const cnt = (v, unit) => (v == null ? "측정되지 않음" : `${Number(v).toLocaleString("ko-KR")}${unit}`);
  const DECISION = { allow: "허용", require_approval: "승인 필요", deny: "차단" };
  const STATE = { open: "대기", running: "실행 중", done: "완료", blocked: "완료 거부/차단", stopped: "중지", exhausted: "시간 소진", handed_off: "이관" };
  const STATUS = { running: "실행 중", queued: "대기열", draft: "시작 전", paused: "일시정지", completed: "완료", partial: "부분 완료", failed: "실패", stopped: "중지", cancelled: "취소", canceled: "취소", interrupted: "중단됨", error: "오류", invalid: "잘못된 Run" };
  const REASON_CODE = { impact_require_approval: "Impact 정책이 승인을 요구" };
  const VERDICT = { recommend_allow: "허용 권고", recommend_ask: "승인 요청 권고", deny: "차단", denied: "차단", blocked: "차단", violation: "위반", violated: "위반", prohibited: "위반" };
  const APPROVAL = { approved: "승인됨", rejected: "거부됨", expired: "만료됨" };

  let runId = null, panel = null, timer = null, controller = null, busy = false, last = 0, contract = null, lastHtml = "";

  const get = (path, signal) => fetch(`/api/runs/${runId}/${path}`, { cache: "no-store", signal }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))));
  const dl = (rows) => `<dl style="display:grid;grid-template-columns:150px 1fr;gap:4px 12px;margin:0;font-size:12px">${rows.map(([k, v]) => `<dt style="color:var(--muted-foreground)">${k}</dt><dd style="margin:0">${v}</dd>`).join("")}</dl>`;
  const section = (title, body, note) => `<div style="margin-top:12px"><div style="font-size:12px;font-weight:500;margin-bottom:4px">${title}${note ? ` <span style="font-weight:400;color:var(--muted-foreground)">${note}</span>` : ""}</div>${body}</div>`;
  const muted = (t) => `<span style="color:var(--muted-foreground)">${t}</span>`;
  const failed = (what) => muted(`${what}을(를) 불러오지 못했습니다`);

  // ---- contract: what the Run was started under ----------------------------------------------------------------------------------
  const contractHtml = (c) => {
    if (!c) return failed("시작 계약");
    if (!c.available) return muted("이 Run에는 시작 계약 파일이 없습니다");
    const goals = c.goal.goals.length
      ? c.goal.goals.map((g, i) => `<div>${esc(g)} ${muted(`· Coverage ${(c.goal.objectives[i]?.coverage || []).length}개`)}</div>`).join("")
      : esc(c.goal.description || "—");
    let roe = muted("사용 안 함 · 기본 제공 교전 규칙만 적용");
    if (c.roe) {
      const p = c.roe.impact_policy;
      roe = `RoE #${esc(c.roe.id)} v${esc(c.roe.version)} ${muted(`· 스냅샷 ${esc(String(c.roe.policy_hash || "").slice(0, 12))}`)}`;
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

  // ---- live state ------------------------------------------------------------------------------------------------------------------
  const liveHtml = (d) => {
    const s = d.summary, u = d.usage, ctl = d.control, view = d.view, fv = d.findings, c = d.contract;
    const rows = [];
    rows.push(["상태", s ? esc(STATUS[s.status] || s.status) + (s.termination_reason ? ` ${muted(`· ${esc(shared()?.label(s.termination_reason) || s.termination_reason)}`)}` : "") : failed("상태")]);
    if (s) rows.push(["진행", `${cnt(s.steps, "단계")} · ${s.duration_sec == null ? "시간 측정되지 않음" : `${Math.round(s.duration_sec)}초`}`]);
    if (view) {
      const active = (view.workers || []).filter((w) => w.current_intent).length;
      rows.push(["Worker", `실행 중 ${active}개 ${muted(`· 설정 ${esc(view.worker_count ?? c?.runtime?.worker_count ?? "—")}개`)}`]);
    }
    if (ctl?.supported) rows.push(["AI 판정(AITL)", `${ctl.aitl ? "켜짐" : "꺼짐"} ${c?.approval?.aitl_at_start != null && Boolean(c.approval.aitl_at_start) !== Boolean(ctl.aitl) ? muted(`· 시작할 때는 ${c.approval.aitl_at_start ? "켜짐" : "꺼짐"}`) : ""}`]);
    if (fv) rows.push(["Finding", `후보 ${cnt(fv.counts?.unique, "개")} ${muted(`· 독립 검증 ${cnt(fv.metrics?.verified, "개")}${fv.mode === "shadow" ? " (참고용 판정)" : ""}`)}`]);
    else rows.push(["Finding", muted("검증 결과 없음")]);
    return dl(rows);
  };

  const tokensHtml = (d) => {
    const u = d.usage;
    if (!u) return failed("토큰 사용량");
    const budget = Number.isInteger(u.budget) ? u.budget : d.contract?.budgets?.run_token_budget;
    const remaining = Number.isInteger(budget) && u.total_tokens != null ? Math.max(0, budget - u.total_tokens) : null;
    const cost = u.cost_usd == null ? "측정되지 않음" : `$${esc(u.cost_usd)}${u.cost_complete ? "" : " (일부 호출만 측정)"}`;
    const exhausted = d.summary?.termination_reason === "token_budget_exhausted";
    return dl([
      ["입력 / 출력", `${num(u.prompt_tokens)} / ${num(u.completion_tokens)}`],
      ["합계", `${num(u.total_tokens)}${budget ? ` / 예산 ${num(budget)}` : ` ${muted("· 예산 없음")}`}`],
      ["캐시 읽기", num(u.cache_read_tokens)],
      ["남은 예산", remaining == null ? "측정되지 않음" : `${num(remaining)} ${muted("(소비 기준)")}`],
      ["모델 호출", `${cnt(u.calls_total, "회")} ${muted(`· 실패 ${cnt(u.failed_calls, "회")} · 재시도 ${cnt(u.retries, "회")}`)}`],
      ["API 비용", cost],
    ]) + (exhausted && budget && u.total_tokens < budget
      ? `<div style="margin-top:4px">${muted("예산 판정은 호출 전에 예약한 양을 포함해 계산하므로 소진으로 종료될 때 소비 토큰이 예산보다 작을 수 있습니다. 예약량은 기록되지 않습니다")}</div>` : "");
  };

  // ---- agents, intents ---------------------------------------------------------------------------------------------------------------
  const agentsHtml = (view) => {
    if (!view) return failed("Agent 정보");
    if (!view.agents) return muted("역할별 사용량은 Run이 끝난 뒤에 기록됩니다. 실행 중에는 아래 Intent 상태를 보세요");
    const KIND = { strategy: "Strategy Agent", pentest: "Pentest Agent", verification: "Verification Agent", orchestrator: "오케스트레이터" };
    return `<table style="width:100%;font-size:12px;border-collapse:collapse"><tbody>${Object.entries(view.agents).map(([name, a]) => {
      const use = a.model === false ? "모델 호출 없음(결정론적)" : a.model === true ? `모델 호출 ${cnt(a.calls, "회")}` : `${a.calls ? `모델 호출 ${cnt(a.calls, "회")}` : "모델 호출 없음"} ${muted(`· ${esc(a.model)}`)}`;
      return `<tr style="border-top:1px solid var(--border)"><td style="padding:3px 8px 3px 0">${esc(KIND[name] || name)}</td><td style="padding:3px 8px">${esc(a.component || "—")}</td><td style="padding:3px 0">${use}${a.total_tokens != null ? ` ${muted(`· 토큰 ${num(a.total_tokens)}`)}` : ""}</td></tr>`;
    }).join("")}</tbody></table>`;
  };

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

  const coverageHtml = (view) => {
    const objectives = view?.objectives || [];
    if (!objectives.length) return muted("구조화된 목표가 없는 Run입니다. Coverage 분모가 정해지지 않았습니다");
    const COVER = { covered: "확보", observed: "관측만", open: "미확보", partial: "일부" };
    return objectives.map((o) => `<div>${esc(o.text || o.objective_id)} ${muted(`· ${esc({ open: "미착수", partially_covered: "일부 확보", covered: "Coverage 확보", met: "목표 달성", abandoned: "포기" }[o.status] || o.status)}`)}${(o.coverage || []).length ? `<div style="margin-left:12px">${o.coverage.map((c) => `${esc(c.item)} ${muted(esc(COVER[c.state] || c.state))}`).join(" · ")}</div>` : ""}</div>`).join("")
      + `<div>${muted("Coverage는 Run 중 계획이 바뀌면 분모도 바뀔 수 있습니다")}</div>`;
  };

  // ---- policy decisions ---------------------------------------------------------------------------------------------------------------
  const traceHtml = (d) => {
    const parts = [];
    const events = (d.events || []).filter((e) => e.event === "approval_requested" || e.event === "approval_decided");
    const decided = new Map(events.filter((e) => e.event === "approval_decided").map((e) => [e.approval_id, e]));
    const requested = events.filter((e) => e.event === "approval_requested");
    if (requested.length) {
      parts.push(`<div style="font-weight:500">승인 요청</div>` + requested.map((e) => {
        const dec = decided.get(e.approval_id);
        const a = e.action || {};
        const why = e.reason_code ? (REASON_CODE[e.reason_code] || e.reason_code) : "";
        return `<div style="border-top:1px solid var(--border);padding:3px 0">${esc(a.method || "")} ${esc(a.target || "")} ${muted(`· ${esc(why || a.detail || "")}${e.approver === "human_only" ? " · 사람만 승인" : ""}`)}<div>${dec ? `${esc(APPROVAL[dec.status] || dec.status)} ${muted(`· ${esc(dec.decided_by || "")}`)}` : "승인 대기"} ${muted(`· 실행 여부는 승인 결과에 따릅니다`)}</div></div>`;
      }).join(""));
    }
    const judgements = d.compliance?.roe?.judgements || [];
    if (judgements.length) {
      parts.push(`<div style="font-weight:500;margin-top:6px">AI 판정(AITL) 기록</div>` + judgements.slice(-8).map((j) => `<div style="border-top:1px solid var(--border);padding:3px 0">${esc(j.method || "")} ${esc(j.url || "")}<div>${esc(VERDICT[String(j.verdict).toLowerCase()] || j.verdict || "—")} ${muted(`· ${esc(j.reason || "")}`)}</div></div>`).join("")
        + (judgements.length > 8 ? `<div>${muted(`최근 8건 · 전체 ${judgements.length}건`)}</div>` : ""));
    }
    const enf = d.compliance?.roe?.enforcement;
    if (!parts.length) {
      parts.push(d.events && d.compliance ? muted("이 Run에는 승인 요청이나 AI 판정 기록이 없습니다") : failed("정책 판정 기록"));
    } else if (enf) {
      parts.push(`<div style="margin-top:6px">${muted(`AI 판정 ${cnt(enf.ai_judged, "건")} · AI 차단 ${cnt(enf.ai_denied, "건")} · 사람 결정 ${cnt(enf.human_decided, "건")} · 사람 거부 ${cnt(enf.human_rejected, "건")}`)}</div>`);
    }
    parts.push(`<div style="margin-top:6px">${muted("범위 이탈 제안과 PolicyGate 차단은 이 Console이 별도 이벤트로 기록하지 않습니다. 위 기록은 승인 요청과 AI 판정만 보여줍니다")}</div>`);
    return parts.join("");
  };

  const render = (d) => section("시작 계약", contractHtml(d.contract), "시작할 때 고정")
    + section("현재 상태", liveHtml(d), "실시간")
    + section("토큰", tokensHtml(d))
    + section("Agent 역할", agentsHtml(d.view), "Strategy · Pentest · Verification")
    + section("Intent", intentsHtml(d.view))
    + section("점검 목표와 Coverage", coverageHtml(d.view))
    + section("정책 판정", traceHtml(d));

  // ---- loading ---------------------------------------------------------------------------------------------------------------------
  const load = async () => {
    if (busy || !panel?.open) return;
    busy = true; last = Date.now();
    window.clearTimeout(timer);
    controller?.abort();
    controller = new AbortController();
    const { signal } = controller, id = runId;
    try {
      const wanted = ["summary", "usage", "control", "agent-events?limit=500", "roe-compliance", "finding-verification"];
      const [view, ...rest] = await Promise.allSettled([shared()?.fetchView(id), ...wanted.map((p) => get(p, signal))]);
      if (id !== runId) return;
      const ok = (r) => (r.status === "fulfilled" ? r.value : null);
      const [summary, usage, control, events, compliance, findings] = rest.map(ok);
      if (contract === null) contract = await get("contract", signal).catch(() => null);
      const body = panel.querySelector("[data-body]");
      const markup = render({ contract: contract ?? null, summary, usage, control, view: ok(view), events: events ? (events.events || events) : null, compliance, findings });
      if (body && markup !== lastHtml) { body.innerHTML = markup; lastHtml = markup; }
    } catch { /* aborted, or the Run went away: keep what is shown */ }
    finally { busy = false; if (panel?.open && id === runId) timer = window.setTimeout(load, POLL_MS); }
  };

  const reset = () => { window.clearTimeout(timer); controller?.abort(); controller = null; contract = null; lastHtml = ""; busy = false; };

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
    panel.innerHTML = `<summary style="cursor:pointer;font-size:12px">Run 계약과 정책 판정</summary><div data-body style="max-height:38vh;overflow:auto;padding:4px 0 8px"></div>`;
    panel.addEventListener("toggle", () => { if (panel.open) { lastHtml = ""; panel.querySelector("[data-body]").innerHTML = muted("불러오는 중…"); load(); } else { window.clearTimeout(timer); controller?.abort(); } });
    anchor.after(panel);
  };

  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; mount(); });
  }).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", mount);
  mount();
})();
