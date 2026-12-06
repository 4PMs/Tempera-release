// Which RoE a new Run is started under, and whether its Impact policy applies. The page never sent `roe_id`, so a Run started here
// ran under the built-in tier only and an Impact policy saved on the RoE page could not reach it. The default stays "사용 안 함"
// (nothing changes unless the operator picks an approved RoE); picking one adds `roe_id` to the Run request, and the backend binds the
// approved snapshot (scope, actions and Impact policy) as it already does for any Run that names a RoE.
(() => {
  "use strict";
  const ID = "tempera-run-roe";
  const WORD = { allow: "허용", require_approval: "승인 필요", deny: "차단" };
  const KEY = "tempera-run-roe-id";
  let rows = [], loadedFor = null, selected = null;

  const read = () => { try { return sessionStorage.getItem(KEY); } catch { return null; } };
  const write = (v) => { try { v ? sessionStorage.setItem(KEY, v) : sessionStorage.removeItem(KEY); } catch {} };
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const decision = (v) => (typeof v === "string" ? v : v?.decision);
  const policyOf = (row) => row?.rules?.compiled_policy?.impact_policy ?? row?.rules?.impact_policy ?? null;

  const nativeFetch = window.fetch;
  window.fetch = async (input, init = {}) => {
    const url = String(input instanceof Request ? input.url : input);
    const method = String(init.method || (input instanceof Request ? input.method : "GET")).toUpperCase();
    if (method === "POST" && /\/api\/runs\/(batch|draft)$/.test(url) && init.body && typeof init.body === "string" && selected) {
      try {
        const body = JSON.parse(init.body);
        body.roe_id = Number(selected);
        return nativeFetch(input, { ...init, body: JSON.stringify(body) });
      } catch { /* not the page's own JSON */ }
    }
    return nativeFetch(input, init);
  };

  const environment = () => {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const match = /^환경 · (\S+)$/.exec(node.nodeValue.trim());
      if (match) return match[1];
    }
    return null;
  };

  // The same words as the RoE page's Impact card. The three categories the Agent enforces are listed with their decision; the others are
  // said not to be enforced, and one that is saved on the RoE anyway is said not to apply. A setting is never described as protection.
  const NOT_ENFORCED = { service_availability: "서비스 가용성", residual_changes: "잔여 변경", system_changes: "시스템 변경" };
  const summary = (row) => {
    if (!row) return "사용 안 함. 기본 제공 교전 규칙만 적용하고 Impact 정책은 적용하지 않습니다";
    const p = policyOf(row);
    const scope = (row.rules?.scope_rules || []).filter((r) => r.value);
    const allowed = scope.filter((r) => r.access_level !== "excluded").length, excluded = scope.length - allowed;
    const scopeText = scope.length ? `대상 범위 허용 ${allowed}개 · 제외 ${excluded}개, Run의 대상 안에서만 적용` : "이 RoE에 지정된 대상 범위 없음";
    if (!p) return `${scopeText}. Impact 정책 없음 — 이 RoE의 범위와 행위 권한만 적용하고 영향 판정은 하지 않습니다`;
    const parts = [["데이터 무결성", p.data_integrity, "deny"], ["업무 부작용", p.business_side_effects, "require_approval"], ["민감 데이터", p.sensitive_data, "require_approval"],
      ["영향을 알 수 없는 행동", p.unknown, "require_approval"], ["영향 신호가 없는 행동", p.no_signal, "allow"]]
      .map(([name, value, fallback]) => `${name} ${WORD[decision(value) || fallback]}`);
    const saved = Object.keys(NOT_ENFORCED).filter((key) => p[key] !== undefined).map((key) => NOT_ENFORCED[key]);
    return `${scopeText}. Impact 범위 사용 · ${parts.join(" · ")}. 승인이 필요한 행동은 사람만 승인합니다. 서비스 가용성·잔여 변경·시스템 변경은 아직 집행되지 않습니다${saved.length ? ` (이 RoE에 저장된 ${saved.join(", ")} 설정은 적용되지 않습니다)` : ""}`;
  };

  const draw = (panel) => {
    const select = panel.querySelector("select");
    const help = panel.querySelector("[data-help]");
    select.innerHTML = `<option value="">사용 안 함</option>${rows.map((r) => `<option value="${r.id}">${esc(r.label)} · v${r.version}${policyOf(r) ? " · Impact 범위 사용" : " · Impact 정책 없음"}</option>`).join("")}`;
    select.value = rows.some((r) => String(r.id) === String(selected)) ? String(selected) : "";
    if (!select.value) { selected = null; write(null); }
    help.textContent = summary(rows.find((r) => String(r.id) === String(selected)));
  };

  const mount = () => {
    if (location.pathname !== "/start") { document.getElementById(ID)?.remove(); return; }
    const anchor = document.getElementById("tempera-roe-rs-mode");
    if (!anchor) return;
    let panel = document.getElementById(ID);
    if (!panel) {
      selected = read();
      // one more cell of the ROE-RS card, not a second card
      panel = document.createElement("div");
      panel.id = ID;
      panel.innerHTML = `<div style="font-size:13px;font-weight:500;margin-bottom:8px">적용할 RoE</div>
        <select aria-label="적용할 RoE" class="h-[30px] w-full rounded-lg border border-border bg-card px-3 text-sm text-foreground shadow-none outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"></select>
        <span data-help style="display:block;margin-top:6px;font-size:12px;color:var(--muted-foreground)"></span>`;
      panel.querySelector("select").addEventListener("change", (event) => { selected = event.target.value || null; write(selected); draw(panel); });
      anchor.append(panel);
      loadedFor = undefined;
      draw(panel);
    }
    const env = environment();
    if (env !== loadedFor) {
      loadedFor = env;
      nativeFetch(`/api/roe${env ? `?environment=${encodeURIComponent(env)}` : ""}`, { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : []))
        .then((list) => { rows = (Array.isArray(list) ? list : []).filter((r) => r.status === "approved" && r.active !== false); draw(panel); })
        .catch(() => {});
    }
  };

  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; mount(); });
  }).observe(document.body, { childList: true, subtree: true });
  mount();
})();
