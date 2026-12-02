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

  const body = () => {
    if (!state.enabled) return `<p class="m-0 text-sm text-muted-foreground">사용 안 함 — 영향 판정 없이 대상 범위와 행위 권한만 적용합니다.</p>`;
    const extras = Object.keys(state.extra).filter((k) => NOT_ENFORCED[k]).map((k) => NOT_ENFORCED[k]);
    return `<p class="m-0 mb-3 text-sm text-muted-foreground">행동이 대상에 미치는 영향별로 처리를 정합니다. 승인이 필요한 행동은 사람만 승인할 수 있고, AI는 참고 의견만 남깁니다.</p>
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
      <p class="m-0 mt-3 text-xs text-muted-foreground">${Object.values(NOT_ENFORCED).join(", ")} 범주는 아직 집행되지 않아 설정할 수 없습니다.${extras.length ? ` 이 RoE에 저장된 ${extras.join(", ")} 설정은 그대로 유지되지만 적용되지 않습니다.` : ""}</p>`;
  };

  const toggle = () => `<label class="flex items-center gap-2 text-sm"><input type="checkbox" data-k="enabled" ${state.enabled ? "checked" : ""} ${readOnly ? "disabled" : ""}>사용</label>`;

  const draw = (section) => {
    section.innerHTML = `<header class="flex min-h-9 flex-wrap items-center justify-between gap-2 px-4 pt-3"><h3 class="m-0 text-sm font-medium">Impact 정책</h3>${toggle()}</header><div class="px-4 pb-4 pt-2">${body()}</div>`;
  };

  const FIELDS = new Set(["data", "dataPaths", "business", "businessPaths", "sensitive", "sensitiveFields", "unknown", "noSignal", "approved", "methods", "resources", "techniques"]);
  const onChange = (event) => {
    const key = event.target?.dataset?.k;
    if (!key || !state) return;
    touched = true;
    if (key === "enabled") { state.enabled = event.target.checked; draw(event.currentTarget); return; }
    if (FIELDS.has(key)) state[key] = event.target.value;
  };

  const readEditor = () => {
    const name = fieldInput("RoE 이름");
    readOnly = !!name?.disabled;
    return name;
  };

  const apply = (section) => {
    const name = readEditor();
    const isNew = [...document.querySelectorAll("h2")].some((e) => e.textContent.trim() === "새 RoE");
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
