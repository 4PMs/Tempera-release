// Impact policy on the RoE editor: what a request may do to the target, decided per kind of effect. The RoE page writes `rules`; this card
// adds `rules.impact_policy` to the same save (POST /api/roe, PUT /api/roe/{id}), and the backend validates it and carries it into the
// approved snapshot the Agent enforces. Only what the ActionBoundary enforces is offered: data integrity, business side effects and
// sensitive data, plus the decisions for unknown and no-signal actions, approved test resources and Safe Proof.
(() => {
  "use strict";
  const ID = "tp-impact-policy";
  const DECISIONS = [["allow", "허용"], ["require_approval", "승인 필요"], ["deny", "차단"]];
  const DEFAULTS = { data_integrity: "deny", business_side_effects: "require_approval", sensitive_data: "require_approval", unknown: "require_approval", no_signal: "allow" };
  // Accepted by the contract, not enforced by the Agent (it reports them as unsupported): never offered as settings.
  const NOT_ENFORCED = { service_availability: "서비스 가용성", residual_changes: "잔여 변경", system_changes: "시스템 변경" };
  const NOT_ENFORCED_HELP = { service_availability: "서비스 장애·과부하", residual_changes: "테스트 후 남는 계정·파일·데이터", system_changes: "운영 계정·서비스·보안 설정 변경" };
  const WORD = Object.fromEntries(DECISIONS);
  // Presets set only the decisions of the impact categories. They never touch the asset scope or the approval path, and none of them
  // allows a category: a person who wants "허용" for one chooses it by hand (직접 설정).
  const PRESETS = [
    ["strict", "보수적", "데이터 무결성·업무 부작용·민감 데이터를 모두 차단합니다", { data: "deny", business: "deny", sensitive: "deny", unknown: "require_approval", noSignal: "allow" }],
    ["default", "기본", "데이터 무결성은 차단, 업무 부작용·민감 데이터는 승인 후 진행합니다", { data: "deny", business: "require_approval", sensitive: "require_approval", unknown: "require_approval", noSignal: "allow" }],
  ];
  const presetOf = (s) => (PRESETS.find(([, , , v]) => Object.entries(v).every(([k, x]) => s[k] === x)) || ["custom"])[0];
  const INPUT = "h-[30px] w-full rounded-lg border border-border bg-card px-3 text-sm text-foreground shadow-none outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50";
  const AREA = "w-full resize-y rounded-md border border-border bg-card px-3 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50";

  let rows = [];                 // the RoE list the page loaded, to find the one being edited
  let state = null;              // what the card shows, and what a save sends
  let loaded = false;            // the editor's own fields have been read and the matching RoE (if any) applied
  let touched = false;
  let readOnly = false;

  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const lines = (text) => [...new Set(String(text || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean))];
  const decisionOf = (v) => (typeof v === "string" ? v : v?.decision);
  const listOf = (v, key) => (v && typeof v === "object" && Array.isArray(v[key]) ? v[key].join("\n") : "");

  const fromPolicy = (policy) => {
    if (!policy || typeof policy !== "object") return { enabled: false, extra: {}, data: DEFAULTS.data_integrity, dataPaths: "", business: DEFAULTS.business_side_effects, businessPaths: "", sensitive: DEFAULTS.sensitive_data, sensitiveFields: "", unknown: DEFAULTS.unknown, noSignal: DEFAULTS.no_signal, approved: "", methods: "", resources: "", techniques: "" };
    const known = new Set(["data_integrity", "business_side_effects", "sensitive_data", "unknown", "no_signal", "approved_test_resources", "safe_proof"]);
    const proof = policy.safe_proof || {};
    return {
      enabled: true,
      extra: Object.fromEntries(Object.entries(policy).filter(([k]) => !known.has(k))),   // kept as they are, so saving never drops them
      data: decisionOf(policy.data_integrity) || DEFAULTS.data_integrity, dataPaths: listOf(policy.data_integrity, "paths"),
      business: decisionOf(policy.business_side_effects) || DEFAULTS.business_side_effects, businessPaths: listOf(policy.business_side_effects, "paths"),
      sensitive: decisionOf(policy.sensitive_data) || DEFAULTS.sensitive_data, sensitiveFields: listOf(policy.sensitive_data, "fields"),
      unknown: decisionOf(policy.unknown) || DEFAULTS.unknown, noSignal: decisionOf(policy.no_signal) || DEFAULTS.no_signal,
      approved: (policy.approved_test_resources || []).join("\n"),
      methods: (proof.methods || []).join(", "), resources: (proof.resources || []).join("\n"), techniques: (proof.techniques || []).join("\n"),
    };
  };

  const build = () => {
    if (!state?.enabled) return null;
    const category = (decision, key, text) => { const items = lines(text); return items.length ? { decision, [key]: items } : { decision }; };
    const policy = {
      ...state.extra,
      data_integrity: category(state.data, "paths", state.dataPaths),
      business_side_effects: category(state.business, "paths", state.businessPaths),
      sensitive_data: category(state.sensitive, "fields", state.sensitiveFields),
      unknown: state.unknown,
      no_signal: state.noSignal,
    };
    const approved = lines(state.approved);
    if (approved.length) policy.approved_test_resources = approved;
    const methods = [...new Set(state.methods.split(/[\s,]+/).map((m) => m.toUpperCase()).filter(Boolean))];
    const resources = lines(state.resources);
    const techniques = lines(state.techniques);
    if (methods.length || resources.length || techniques.length) policy.safe_proof = { ...(methods.length ? { methods } : {}), ...(resources.length ? { resources } : {}), ...(techniques.length ? { techniques } : {}) };
    return policy;
  };

  // The page saves with fetch and a JSON body. The card's policy rides along; without the card on screen the request is untouched.
  const nativeFetch = window.fetch;
  window.fetch = async (input, init = {}) => {
    const url = String(input instanceof Request ? input.url : input);
    const method = String(init.method || (input instanceof Request ? input.method : "GET")).toUpperCase();
    if (method === "GET" && /\/api\/roe(\?|$)/.test(url)) {
      const response = await nativeFetch(input, init);
      response.clone().json().then((data) => { if (Array.isArray(data)) rows = data; }).catch(() => {});
      return response;
    }
    const saving = (method === "POST" && /\/api\/roe(\?|$)/.test(url)) || (method === "PUT" && /\/api\/roe\/\d+(\?|$)/.test(url));
    if (saving && init.body && typeof init.body === "string" && document.getElementById(ID) && loaded && !readOnly) {
      try {
        const body = JSON.parse(init.body);
        body.rules = { ...(body.rules || {}) };
        const policy = build();
        if (policy) body.rules.impact_policy = policy; else delete body.rules.impact_policy;
        return nativeFetch(input, { ...init, body: JSON.stringify(body) });
      } catch { /* not the page's own JSON: send it as it is */ }
    }
    return nativeFetch(input, init);
  };

  const fieldInput = (name) => {
    const label = [...document.querySelectorAll("div.text-sm.font-medium")].find((e) => e.textContent.trim().startsWith(name));
    return label ? label.parentElement.querySelector("input,textarea") : null;
  };

  const select = (key, value) => `<select data-k="${key}" class="${INPUT}" ${readOnly ? "disabled" : ""}>${DECISIONS.map(([v, t]) => `<option value="${v}" ${v === value ? "selected" : ""}>${t}</option>`).join("")}</select>`;
  const area = (key, value, placeholder, rowsN = 3) => `<textarea data-k="${key}" rows="${rowsN}" class="${AREA}" placeholder="${readOnly ? "" : esc(placeholder)}" ${readOnly ? "disabled" : ""}>${esc(value)}</textarea>`;
  const field = (title, control, help) => `<div class="grid gap-1.5" style="align-content:start"><div class="text-sm font-medium">${title}</div>${control}${help ? `<div class="text-xs text-muted-foreground">${help}</div>` : ""}</div>`;

  const presetBar = () => {
    const current = presetOf(state);
    const button = (id, label, on) => `<button type="button" data-preset="${id}" aria-pressed="${on}" ${readOnly || id === "custom" ? "disabled" : ""} class="h-7 rounded-md border px-3 text-xs ${on ? "border-foreground/40 bg-secondary text-foreground" : "border-border text-muted-foreground"} disabled:cursor-default">${label}</button>`;
    const info = (PRESETS.find(([id]) => id === current) || [])[2] || "아래 설정이 어느 프리셋과도 일치하지 않습니다";
    return `<div class="mb-3 flex flex-wrap items-center gap-2" role="group" aria-label="Impact 프리셋">${PRESETS.map(([id, label]) => button(id, label, current === id)).join("")}${button("custom", "직접 설정", current === "custom")}<span class="text-xs text-muted-foreground">${info}</span></div>`;
  };

  const notEnforcedRows = () => `<div class="mt-3 border-t border-border pt-3"><div class="mb-1 text-sm font-medium">아직 집행되지 않는 범주</div>${Object.entries(NOT_ENFORCED).map(([key, name]) => {
    const kept = state.extra[key] !== undefined ? ` · 저장된 값 ${esc(WORD[decisionOf(state.extra[key])] || "—")} (적용되지 않음)` : "";
    return `<div class="flex flex-wrap items-baseline justify-between gap-2 py-1 text-sm text-muted-foreground"><span>${name} <span class="text-xs">${NOT_ENFORCED_HELP[key]}</span></span><span class="text-xs">집행 안 됨${kept}</span></div>`;
  }).join("")}</div>`;

  const body = () => {
    if (!state.enabled) return `<p class="m-0 text-sm text-muted-foreground">사용 안 함 — 영향 판정 없이 대상 범위와 행위 권한만 적용합니다.</p>`;
    return `<p class="m-0 mb-3 text-sm text-muted-foreground">고객이 막으려는 피해별로 처리를 정합니다. 위험한 요청은 막되, 허용된 비파괴 방식이 있으면 그것으로 취약점 확인을 이어갑니다. 승인이 필요한 행동은 사람만 승인할 수 있고, AI는 참고 의견만 남깁니다.</p>
      ${presetBar()}
      <div class="grid gap-3 md:grid-cols-2" style="align-items:start">
        ${field("데이터 무결성", select("data", state.data) + area("dataPaths", state.dataPaths, "/app/records"), "데이터를 바꾸거나 지우는 요청. 경로를 적으면 그 경로의 요청에 적용합니다. 줄마다 하나.")}
        ${field("업무 부작용", select("business", state.business) + area("businessPaths", state.businessPaths, "/app/checkout"), "결제, 주문, 발송처럼 업무에 영향을 주는 요청. 줄마다 하나.")}
        ${field("민감 데이터", select("sensitive", state.sensitive) + area("sensitiveFields", state.sensitiveFields, "password\ntoken"), "다루면 안 되는 필드 이름. 줄마다 하나.")}
        <div class="grid gap-3" style="align-content:start">
          ${field("영향을 알 수 없는 행동", select("unknown", state.unknown), "위 범주로 분류할 수 없는 행동")}
          ${field("영향 신호가 없는 행동", select("noSignal", state.noSignal), "읽기 요청처럼 영향 신호가 보이지 않는 행동. 신호가 없다는 것이 안전하다는 뜻은 아닙니다.")}
        </div>
        ${field("승인된 테스트 리소스", area("approved", state.approved, "/app/sandbox"), "이 경로 아래의 행동은 위 설정과 관계없이 허용됩니다. 줄마다 하나.")}
        <div class="grid gap-3" style="align-content:start">
          ${field("Safe Proof 방식", `<input data-k="methods" class="${INPUT}" placeholder="${readOnly ? "" : "GET, HEAD"}" value="${esc(state.methods)}" ${readOnly ? "disabled" : ""}>`, "차단된 행동 대신 검증에 쓸 수 있는 요청 방식")}
          ${field("Safe Proof 경로", area("resources", state.resources, "/app/status", 2), "대체 요청이 닿을 수 있는 경로")}
          ${field("Safe Proof 목적", area("techniques", state.techniques, "verify exposure", 2), "비워 두면 목적을 제한하지 않습니다")}
        </div>
      </div>
      ${notEnforcedRows()}
      <div data-effective class="mt-3 border-t border-border pt-3" aria-live="polite"></div>`;
  };

  const toggle = () => `<label class="flex items-center gap-2 text-sm"><input type="checkbox" data-k="enabled" ${state.enabled ? "checked" : ""} ${readOnly ? "disabled" : ""}>사용</label>`;

  // What the Agent will read, as the backend computes it from this card's policy (POST /api/roe/impact-preview). Nothing here is worked out in
  // the browser, and a failed request is shown as a failure, never as a result.
  let previewSeq = 0, previewTimer = 0;
  const effectiveRow = (name, decision, detail, enforced = true) => `<div class="flex flex-wrap items-baseline justify-between gap-2 border-t border-border py-1.5 text-sm first:border-t-0"><span>${name}${detail ? ` <span class="text-xs text-muted-foreground">${detail}</span>` : ""}</span><span class="${enforced ? "" : "text-muted-foreground"}">${enforced ? esc(WORD[decision] || decision) : "집행 안 됨"}</span></div>`;
  const paintEffective = (section, result) => {
    const box = section.querySelector("[data-effective]");
    if (!box) return;
    const head = `<div class="mb-1 text-sm font-medium">적용될 정책 <span class="text-xs font-normal text-muted-foreground">백엔드가 읽는 값 · 승인된 버전만 새 Run에 적용됩니다</span></div>`;
    if (result.status === "loading") { box.innerHTML = `${head}<div class="text-sm text-muted-foreground">확인하는 중…</div>`; return; }
    if (result.status === "error") { box.innerHTML = `${head}<div role="alert" class="text-sm text-destructive">적용될 정책을 확인하지 못했습니다. ${esc(result.message)}</div>`; return; }
    const p = result.policy, c = p.categories;
    const list = (items) => (items && items.length ? ` · ${items.map(esc).join(", ")}` : "");
    const proof = p.safe_proof, hasProof = proof.methods.length || proof.resources.length || proof.techniques.length;
    box.innerHTML = head
      + effectiveRow("데이터 무결성", c.data_integrity.decision, list(c.data_integrity.paths) || "모든 경로")
      + effectiveRow("업무 부작용", c.business_side_effects.decision, list(c.business_side_effects.paths) || "모든 경로")
      + effectiveRow("민감 데이터", c.sensitive_data.decision, list(c.sensitive_data.fields) || "모든 필드")
      + effectiveRow("영향을 알 수 없는 행동", p.unknown, "")
      + effectiveRow("영향 신호가 없는 행동", p.no_signal, "")
      + effectiveRow("승인된 테스트 리소스", p.approved_test_resources.length ? "allow" : "—", p.approved_test_resources.length ? list(p.approved_test_resources) : "없음")
      + effectiveRow("Safe Proof", hasProof ? "allow" : "—", hasProof ? ` · ${[proof.methods.join(", "), proof.resources.join(", ")].filter(Boolean).join(" ")}${proof.techniques.length ? ` · 목적 ${proof.techniques.map(esc).join(", ")}` : ""}` : "설정 없음 · 차단된 행동의 대체 검증을 하지 않습니다")
      + `<div class="mt-1 text-xs text-muted-foreground">Safe Proof는 대체 요청을 같은 RoE로 다시 판정한 뒤에만 보내며, 시도했다는 사실만으로 원래 취약점의 영향이 증명된 것으로 처리하지 않습니다.</div>`;
  };
  const refresh = (section) => {
    clearTimeout(previewTimer);
    if (!state?.enabled) { const box = section.querySelector("[data-effective]"); if (box) box.innerHTML = ""; return; }
    const seq = ++previewSeq;
    paintEffective(section, { status: "loading" });
    previewTimer = setTimeout(async () => {
      try {
        const response = await nativeFetch("/api/roe/impact-preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ impact_policy: build() }) });
        const data = await response.json().catch(() => ({}));
        if (seq !== previewSeq) return;
        if (!response.ok) paintEffective(section, { status: "error", message: response.status === 403 ? "운영자 제어 권한이 없습니다." : typeof data.detail === "string" ? data.detail : `서버가 ${response.status}로 답했습니다.` });
        else paintEffective(section, { status: "ok", policy: data.impact_policy });
      } catch { if (seq === previewSeq) paintEffective(section, { status: "error", message: "서버에 연결하지 못했습니다." }); }
    }, 300);
  };

  const draw = (section) => {
    section.innerHTML = `<header class="flex min-h-9 flex-wrap items-center justify-between gap-2 px-4 pt-3"><h3 class="m-0 text-sm font-medium">Impact 범위 <span class="text-xs font-normal text-muted-foreground">어디까지 허용할 것인가</span></h3>${toggle()}</header><div class="px-4 pb-4 pt-2">${body()}</div>`;
    refresh(section);
  };

  const FIELDS = new Set(["data", "dataPaths", "business", "businessPaths", "sensitive", "sensitiveFields", "unknown", "noSignal", "approved", "methods", "resources", "techniques"]);
  const onChange = (event) => {
    const key = event.target?.dataset?.k;
    if (!key || !state) return;
    touched = true;
    if (key === "enabled") { state.enabled = event.target.checked; draw(event.currentTarget); return; }
    // A select redraws (the preset shown follows it); a text field only refreshes the summary, so typing and tabbing keep their focus.
    if (FIELDS.has(key)) { state[key] = event.target.value; if (event.type === "change" && event.target.tagName === "SELECT") draw(event.currentTarget); else refresh(event.currentTarget); }
  };
  const onClick = (event) => {
    const id = event.target?.closest?.("[data-preset]")?.dataset?.preset;
    const preset = PRESETS.find(([key]) => key === id);
    if (!preset || !state || readOnly) return;
    touched = true;
    Object.assign(state, preset[3]);
    draw(event.currentTarget);
  };

  // The page's own blocks keep their place; these words only say which scope each one belongs to.
  const label = (title, note) => {
    const h3 = [...document.querySelectorAll("h3")].find((e) => e.textContent.trim() === title);
    if (h3 && !h3.querySelector("[data-scope-note]")) h3.insertAdjacentHTML("beforeend", ` <span data-scope-note class="text-xs font-normal text-muted-foreground">${note}</span>`);
  };

  const readEditor = () => {
    const name = fieldInput("RoE 이름");
    readOnly = !!name?.disabled;
    return name;
  };

  const apply = (section) => {
    const name = readEditor();
    // A RoE not saved yet is "새 RoE", or one started from a template (titled with the template's name): the header carries no "v<version>" until it is saved.
    const title = [...document.querySelectorAll("h2")].find((e) => e.textContent.trim() === "새 RoE" || (name?.value && e.textContent.trim() === name.value));
    const isNew = !!title && (title.textContent.trim() === "새 RoE" || !/^v\d+/.test(title.nextElementSibling?.textContent.trim() || ""));
    if (!loaded && !touched) {
      if (isNew) { state = fromPolicy(null); loaded = true; }
      else if (name?.value) {
        const same = rows.filter((r) => r.label === name.value);
        const row = same.sort((a, b) => (b.id || 0) - (a.id || 0))[0];
        if (row) { state = fromPolicy(row.rules?.impact_policy ?? row.rules?.compiled_policy?.impact_policy ?? null); loaded = true; }
      }
    }
    if (!state) return false;
    draw(section);
    return true;
  };

  const mount = () => {
    const onEditor = location.pathname === "/roe" && [...document.querySelectorAll("h3")].some((e) => e.textContent.trim() === "자격증명 · 데이터");
    if (onEditor) { label("대상 범위", "Asset Scope · 어디를 점검할 것인가"); label("행위 권한", "기존 방식 · 호환을 위해 유지"); }
    let section = document.getElementById(ID);
    if (!onEditor) {
      if (section) { section.remove(); state = null; loaded = false; touched = false; }
      return;
    }
    if (section) {
      // the editor's read-only state can change under the card (a new version is started)
      const was = readOnly; readEditor();
      if (was !== readOnly && state) draw(section);
      if (!loaded) apply(section);
      return;
    }
    const anchor = [...document.querySelectorAll("h3")].find((e) => e.textContent.trim() === "자격증명 · 데이터")?.closest("section");
    if (!anchor) return;
    section = document.createElement("section");
    section.id = ID;
    section.className = "scroll-mt-4 rounded-lg border border-border bg-card";
    section.addEventListener("input", onChange);
    section.addEventListener("change", onChange);
    section.addEventListener("click", onClick);
    state = null; loaded = false; touched = false;
    anchor.after(section);
    apply(section);
  };

  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; mount(); });
  }).observe(document.body, { childList: true, subtree: true });
  mount();
  if (typeof module !== "undefined") module.exports = { build, fromPolicy };
})();
