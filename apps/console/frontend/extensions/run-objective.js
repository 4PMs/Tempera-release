// New Run: the Run's structured objectives, and a review of the Run contract before it starts.
//
// Objectives: the Run request already takes `objectives` (goal, Coverage, completion conditions; see console/contracts/models.py
// ObjectiveSpec and runs/coverage_config.py) and the Agent's Scheduler and Verification credit that Coverage, but the form never sent
// it. The card here adds it to the request. An objective's asset scope is always the Run's own target; it is not an input.
//
// Review: before the Run is started, the request the page is about to send (with everything the other extensions added) goes to
// POST /api/runs/contract-preview, which returns the agent config a start would write. What the dialog shows is that answer, not a
// calculation of the page. A request the backend would refuse is refused here with the backend's reason, and nothing is started.
//
// This script is listed first in index.html on purpose: extensions wrap window.fetch, the one loaded first sees the request last,
// after the others have added their fields.
(() => {
  "use strict";
  if (window.__temperaRunObjective) return;
  window.__temperaRunObjective = true;

  const CARD = "tempera-run-objective";
  const DIALOG = "tempera-run-review";
  const KEY = "tempera-run-objectives";
  const MAX = 8;
  const DECISION = { allow: "허용", require_approval: "승인 필요", deny: "차단" };
  const nativeFetch = window.fetch.bind(window);

  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const lines = (text) => [...new Set(String(text || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean))];
  const blank = () => ({ goal: "", preset: "", coverage: "", conditions: "" });

  let state = { enabled: false, items: [blank()] };
  let presets = null;          // from the server; null until read, [] when it could not be
  let presetsFailed = false;
  try { const saved = JSON.parse(sessionStorage.getItem(KEY) || "null"); if (saved && Array.isArray(saved.items) && saved.items.length) state = { enabled: !!saved.enabled, items: saved.items.slice(0, MAX) }; } catch { /* no saved state */ }
  const persist = () => { try { sessionStorage.setItem(KEY, JSON.stringify(state)); } catch { /* storage unavailable */ } };

  // What the request carries, or an error to show instead.
  const objectives = () => {
    if (!state.enabled) return { list: [] };
    const list = [];
    for (const [index, item] of state.items.entries()) {
      const goal = item.goal.trim();
      if (!goal && !item.coverage.trim() && !item.conditions.trim() && !item.preset) continue;
      if (!goal) return { error: `목표 ${index + 1}: 목표를 적어 주세요` };
      if (goal.length > 400) return { error: `목표 ${index + 1}: 400자 이내로 적어 주세요` };
      const entry = { goal };
      if (item.preset) entry.preset = item.preset;
      const coverage = lines(item.coverage);
      if (coverage.length && !item.preset) entry.coverage = coverage;
      const conditions = lines(item.conditions);
      if (conditions.length) entry.completion_conditions = conditions;
      list.push(entry);
    }
    const goals = list.map((o) => o.goal);
    if (new Set(goals).size !== goals.length) return { error: "목표는 서로 달라야 합니다" };
    return { list };
  };

  // ---- the card -------------------------------------------------------------------------------------------------------------------
  const INPUT = "h-[30px] w-full rounded-lg border border-border bg-card px-3 text-sm text-foreground shadow-none outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring";
  const AREA = "w-full resize-y rounded-md border border-border bg-card px-3 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring";
  const BTN = "h-7 rounded-md border border-border px-3 text-xs text-foreground";

  const row = (item, index) => {
    const preset = (presets || []).find((p) => p.id === item.preset);
    const presetSelect = `<select data-k="preset" class="${INPUT}" aria-label="목표 프리셋"><option value="">직접 지정</option>${(presets || []).map((p) => `<option value="${esc(p.id)}" ${p.id === item.preset ? "selected" : ""}>${esc(p.id)}</option>`).join("")}</select>`;
    const coverage = preset
      ? `<div class="text-xs text-muted-foreground">서버가 채우는 Coverage: ${preset.coverage.map(esc).join(", ")}</div>`
      : `<textarea data-k="coverage" rows="3" class="${AREA}" aria-label="필요한 Coverage" placeholder="필요한 Coverage, 줄마다 하나">${esc(item.coverage)}</textarea>`;
    return `<div data-row="${index}" class="grid gap-2 border-t border-border pt-3 first:border-t-0 first:pt-0" style="align-content:start">
      <div class="flex items-center justify-between gap-2"><span class="text-sm font-medium">목표 ${index + 1}</span>${state.items.length > 1 ? `<button type="button" data-remove="${index}" class="${BTN}">삭제</button>` : ""}</div>
      <input data-k="goal" maxlength="400" class="${INPUT}" aria-label="목표" placeholder="확인할 것, 예: 노출된 설정 파일과 백업 파일 점검" value="${esc(item.goal)}">
      <div class="grid gap-2 md:grid-cols-2" style="align-items:start">
        <div class="grid gap-1.5" style="align-content:start">${presetSelect}${coverage}</div>
        <textarea data-k="conditions" rows="3" class="${AREA}" aria-label="완료 조건" placeholder="완료 조건, 줄마다 하나. 비우면 에이전트가 검증한 Coverage로 판단합니다">${esc(item.conditions)}</textarea>
      </div></div>`;
  };

  const draw = (card) => {
    const unsupported = presetsFailed ? `<div role="alert" class="text-xs text-destructive">목표 프리셋을 불러오지 못했습니다. 직접 지정은 사용할 수 있습니다.</div>` : "";
    card.innerHTML = `<div class="flex flex-wrap items-center justify-between gap-2"><div><span class="text-sm font-medium">점검 목표</span> <span class="text-xs text-muted-foreground">이 Run에서 무엇을 확인할 것인가</span></div>
      <label class="flex items-center gap-2 text-sm"><input type="checkbox" data-enabled ${state.enabled ? "checked" : ""}>구조화된 목표 사용</label></div>
      <p class="m-0 mt-1 text-xs text-muted-foreground">${state.enabled
        ? "선택한 시나리오에 더해, 목표와 필요한 Coverage를 에이전트의 계획과 검증에 전달합니다. 점검 범위는 이 Run의 대상 안으로 제한되며 여기서 넓힐 수 없습니다."
        : "사용 안 함 — 선택한 시나리오만 적용합니다."}</p>
      ${state.enabled ? `<div class="mt-3 grid gap-3">${state.items.map(row).join("")}${state.items.length < MAX ? `<div><button type="button" data-add class="${BTN}">목표 추가</button></div>` : ""}${unsupported}
        <div class="text-xs text-muted-foreground">인증·접근 제어 같은 분류형 목표는 아직 지원하지 않습니다. 서버가 지원하는 프리셋: ${presets ? (presets.map((p) => esc(p.id)).join(", ") || "없음") : "확인 중"}.</div>
        <div data-error role="alert" class="text-xs text-destructive"></div></div>` : ""}`;
  };

  const onInput = (event) => {
    const card = event.currentTarget, target = event.target;
    if (target.matches("[data-enabled]")) { state.enabled = target.checked; persist(); draw(card); return; }
    const rowEl = target.closest("[data-row]"), key = target.dataset?.k;
    if (!rowEl || !key) return;
    state.items[Number(rowEl.dataset.row)][key] = target.value;
    persist();
    if (key === "preset") draw(card);        // the Coverage box is replaced by the server's list
    else { const e = card.querySelector("[data-error]"); if (e) e.textContent = objectives().error || ""; }
  };
  const onClick = (event) => {
    const card = event.currentTarget;
    const add = event.target.closest("[data-add]"), remove = event.target.closest("[data-remove]");
    if (add && state.items.length < MAX) { state.items.push(blank()); persist(); draw(card); }
    if (remove) { state.items.splice(Number(remove.dataset.remove), 1); if (!state.items.length) state.items.push(blank()); persist(); draw(card); }
  };

  const loadPresets = () => {
    if (presets !== null) return;
    presets = [];
    nativeFetch("/api/runs/objective-presets", { cache: "no-store" })
      .then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then((list) => { presets = Array.isArray(list) ? list : []; })
      .catch(() => { presetsFailed = true; })
      .finally(() => { const card = document.getElementById(CARD); if (card) draw(card); });
  };

  const mount = () => {
    if (location.pathname !== "/start") { document.getElementById(CARD)?.remove(); return; }
    const anchor = document.getElementById("tempera-roe-rs-mode");
    if (!anchor || !anchor.parentElement) return;
    let card = document.getElementById(CARD);
    if (!card) {
      card = document.createElement("section");
      card.id = CARD;
      card.style.cssText = "margin:0 0 12px;padding:12px 16px;border:1px solid var(--border);border-radius:10px;background:var(--card);color:var(--foreground)";
      card.addEventListener("input", onInput);
      card.addEventListener("change", onInput);
      card.addEventListener("click", onClick);
      loadPresets();
      draw(card);
    }
    if (card.previousElementSibling !== anchor) anchor.after(card);
  };

  // ---- the review before a Run starts ---------------------------------------------------------------------------------------------
  const dl = (rows) => `<dl style="display:grid;grid-template-columns:150px 1fr;gap:6px 12px;margin:0;font-size:13px">${rows.map(([k, v]) => `<dt style="color:var(--muted-foreground)">${k}</dt><dd style="margin:0">${v}</dd>`).join("")}</dl>`;
  const list = (items) => (items && items.length ? items.map(esc).join(", ") : "없음");

  const reviewHtml = (c, count, entered, draft) => {
    const o = c.goal.objectives || [];
    const goals = c.goal.goals.length
      ? c.goal.goals.map((g, i) => `<div>${esc(g)} <span style="color:var(--muted-foreground)">· Coverage ${o[i]?.coverage?.length || 0}개${o[i]?.completion_conditions?.length ? ` · 완료 조건 ${o[i].completion_conditions.length}개` : ""}</span></div>`).join("")
      : `<span style="color:var(--muted-foreground)">구조화된 목표 없음 · ${draft ? "첫 지시가 목표가 됩니다" : "선택한 시나리오 기준"}</span>`;
    let roe = c.roe_tier ? `기본 제공 교전 규칙 · ${esc(c.roe_tier)}` : "사용 안 함 · 기본 제공 교전 규칙만 적용";
    if (c.roe) {
      const p = c.roe.impact_policy;
      roe = `RoE #${esc(c.roe.id)} v${esc(c.roe.version)} <span style="color:var(--muted-foreground)">· ${esc(String(c.roe.policy_hash || "").slice(0, 12))}</span>`;
      if (!p) roe += `<div style="color:var(--muted-foreground)">Impact 정책 없음 · 영향 판정은 하지 않습니다</div>`;
      else {
        const cat = p.categories;
        roe += `<div>데이터 무결성 ${DECISION[cat.data_integrity.decision]} · 업무 부작용 ${DECISION[cat.business_side_effects.decision]} · 민감 데이터 ${DECISION[cat.sensitive_data.decision]}</div>
          <div>영향을 알 수 없는 행동 ${DECISION[p.unknown]} · 영향 신호가 없는 행동 ${DECISION[p.no_signal]}</div>`
          + (p.safe_proof.methods.length || p.safe_proof.resources.length ? `<div>Safe Proof ${esc(p.safe_proof.methods.join(", "))} ${esc(p.safe_proof.resources.join(", "))}</div>` : "")
          + `<div style="color:var(--muted-foreground)">서비스 가용성·잔여 변경·시스템 변경은 아직 집행되지 않습니다${p.not_enforced_set.length ? ` (이 RoE에 설정됨: ${p.not_enforced_set.length}개, 적용되지 않음)` : ""}</div>`;
      }
    }
    const r = c.runtime, b = c.budgets;
    const steps = r.max_steps == null ? `제한 없음 <span style="color:var(--muted-foreground)">· 목표 달성·정체·토큰 예산·정책·시간 제한에서 멈춥니다</span>` : `${esc(r.max_steps)}단계`;
    // Mobile profiles run the local, read-only Android adapter and therefore
    // deliberately have no model contract.  Do not make the generic Run
    // review assume that every profile has an LLM provider.
    const model = c.model
      ? `${esc(c.model.provider)} · ${esc(c.model.model)}${c.model.api_key === "missing" ? ` <span style="color:var(--destructive,#dc2626)">· API 키 없음</span>` : ""}`
      : "로컬 Android 어댑터 · LLM 호출 없음";
    const mobileTarget = c.mobile ? `${esc(c.mobile.device_ref)} · ${esc(c.mobile.package_name)}` : "";
    return `${count > 1 ? `<div style="margin-bottom:10px;font-size:12px;color:var(--muted-foreground)">Run ${count}개가 같은 설정으로 만들어집니다. 첫 번째 요청 기준입니다.</div>` : ""}
      ${dl([
        ["대상", `${esc(entered || c.target || mobileTarget)}${entered && entered !== c.target ? ` <span style="color:var(--muted-foreground)">→ 에이전트가 보는 주소 ${esc(c.target)}</span>` : ""}${c.environment ? ` <span style="color:var(--muted-foreground)">· 환경 ${esc(c.environment)}</span>` : ""}`],
        ["점검 목표", goals],
        ["범위", `대상 ${c.scope.include.length || 1}개 · 제외 ${c.scope.exclude.length}개 · 금지 ${c.scope.forbidden.length}개 <span style="color:var(--muted-foreground)">· 목표의 범위는 이 대상 안으로 제한됩니다</span>`],
        ["교전 규칙", roe],
        ["승인", c.approval.mode === "approve" ? "승인이 필요한 행동은 모두 사람이 승인합니다" : "Impact 정책이 승인을 요구한 행동은 사람만 승인합니다. 그 밖의 승인 대기 행동은 AI 판정(AITL)이 맡습니다"],
        ["모델", model],
        ["실행 예산", `토큰 ${b.run_token_budget == null ? "제한 없음" : Number(b.run_token_budget).toLocaleString()} · 병렬 Worker ${esc(r.worker_count)} · 시간 ${esc(r.max_run_seconds)}초 · 단계 ${steps}`],
        ["완료 기준", c.goal.goals.length ? `목표별 Coverage를 독립 검증이 확인할 때. ${o.some((x) => x.completion_conditions?.length) ? "완료 조건이 있는 목표는 그 조건도 확인합니다" : ""}` : "에이전트가 목표 달성을 보고하고 검증될 때"],
      ])}`;
  };

  let pending = null;          // one decision for the requests a single click on "시작" sends
  const confirmStart = (contract, count, entered, draft) => {
    if (pending) return pending;
    pending = new Promise((resolve) => {
      const previous = document.activeElement;
      const overlay = document.createElement("div");
      overlay.id = DIALOG;
      overlay.style.cssText = "position:fixed;inset:0;z-index:60;display:grid;place-items:center;background:rgba(0,0,0,.45);padding:16px";
      overlay.innerHTML = `<div role="dialog" aria-modal="true" aria-label="시작 전 확인" style="width:min(680px,100%);max-height:90vh;overflow:auto;border:1px solid var(--border);border-radius:12px;background:var(--card);color:var(--foreground);padding:20px">
        <div style="font-size:15px;font-weight:500;margin-bottom:4px">${draft ? "빠른 Run 만들기 전 확인" : "시작 전 확인"}</div>
        <div style="font-size:12px;color:var(--muted-foreground);margin-bottom:14px">서버가 이 요청으로 만들 Run 계약입니다. 승인된 교전 규칙과 범위는 여기서 바꿀 수 없습니다.${draft ? " 빠른 Run은 첫 지시를 보내면 시작하며, 이 계약은 지금 고정됩니다." : ""}</div>
        ${reviewHtml(contract, count, entered, draft)}
        <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:18px"><button type="button" data-cancel class="${BTN}" style="height:32px">취소</button>
        <button type="button" data-go style="height:32px;padding:0 14px;border-radius:6px;border:0;background:var(--primary,#7c3aed);color:var(--primary-foreground,#fff);font-size:13px">${draft ? "만들기" : "시작"}</button></div></div>`;
      const done = (ok) => { document.removeEventListener("keydown", onKey, true); overlay.remove(); previous?.focus?.(); pending = null; resolve(ok); };
      const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); done(false); } };
      overlay.querySelector("[data-cancel]").addEventListener("click", () => done(false));
      overlay.querySelector("[data-go]").addEventListener("click", () => done(true));
      document.addEventListener("keydown", onKey, true);
      document.body.append(overlay);
      overlay.querySelector("[data-go]").focus();
    });
    return pending;
  };

  const refusal = (status, detail) => new Response(JSON.stringify({ detail }), { status, headers: { "Content-Type": "application/json" } });
  let inFlight = null, requests = 0;

  window.fetch = async (input, init = {}) => {
    const url = String(input instanceof Request ? input.url : input);
    const method = String(init.method || (input instanceof Request ? input.method : "GET")).toUpperCase();
    if (method !== "POST" || !/\/api\/runs\/(batch|draft)$/.test(url) || typeof init.body !== "string" || location.pathname !== "/start") return nativeFetch(input, init);
    let body;
    try { body = JSON.parse(init.body); } catch { return nativeFetch(input, init); }

    const chosen = objectives();
    if (chosen.error) { const e = document.querySelector(`#${CARD} [data-error]`); if (e) e.textContent = chosen.error; return refusal(422, chosen.error); }
    if (chosen.list.length) body.objectives = chosen.list; else delete body.objectives;
    const request = { ...init, body: JSON.stringify(body) };

    // The requests of one click share one review.
    requests += 1;
    if (!inFlight) {
      inFlight = (async () => {
        let response;
        try {
          response = await nativeFetch("/api/runs/contract-preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: request.body });
        } catch { return { error: "서버에 연결하지 못했습니다. Run을 시작하지 않았습니다.", status: 503 }; }
        const data = await response.json().catch(() => ({}));
        if (!response.ok) return { error: typeof data.detail === "string" ? data.detail : `서버가 ${response.status}로 답했습니다.`, status: response.status === 403 ? 403 : 422 };
        const ok = await confirmStart(data, requests, body.target_url || body.target || "", /\/draft$/.test(url));
        return ok ? { ok: true } : { error: "시작을 취소했습니다.", status: 409 };
      })().finally(() => setTimeout(() => { inFlight = null; requests = 0; }, 1500));
    }
    const verdict = await inFlight;
    if (!verdict.ok) return refusal(verdict.status, verdict.error);
    return nativeFetch(input, request);
  };

  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; mount(); });
  }).observe(document.body, { childList: true, subtree: true });
  mount();
  if (typeof module !== "undefined") module.exports = { objectives };
})();
