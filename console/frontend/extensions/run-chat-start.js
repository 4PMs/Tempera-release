// ARTEX-style Run start: type a message in the Run list panel and it starts a pentest Run directly,
// instead of first opening the full "새 Run" form. The form stays available for picking exact scenarios.
(() => {
  "use strict";
  const STYLE_ID = "tp-chatstart-style";
  const ENV_KEY = "tempera-target-environment";
  const REFRESH_MS = 20000;
  let state = { model: null, providers: [], environment: null, envMap: new Map(), busy: false, error: "", text: "", approvalAuto: true, modelOpen: false };

  const css = `
.tp-cs{display:flex;flex-direction:column;gap:6px;flex:none;padding:12px 16px;border-bottom:1px solid var(--border)}
.tp-cs-box{display:flex;align-items:flex-end;gap:6px;border:1px solid var(--border);border-radius:10px;background:var(--card);padding:6px 6px 6px 12px;transition:border-color .15s ease-out}
.tp-cs-box:focus-within{border-color:color-mix(in oklab,var(--foreground) 35%,var(--border))}
.tp-cs textarea{flex:1;min-width:0;resize:none;border:0;background:transparent;color:var(--foreground);font:inherit;font-size:13px;line-height:20px;padding:6px 0;max-height:96px;outline:none}
.tp-cs textarea::placeholder{color:var(--muted-foreground)}
.tp-cs-send{flex:none;display:grid;place-items:center;width:28px;height:28px;border:0;border-radius:8px;background:var(--primary);color:var(--primary-foreground);cursor:pointer;transition:opacity .15s ease-out}
.tp-cs-send:disabled{opacity:.4;cursor:not-allowed}
.tp-cs-meta{display:flex;align-items:center;gap:6px;min-height:16px;font-size:11px;color:var(--muted-foreground);overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.tp-cs-meta button{border:0;background:transparent;padding:0;color:inherit;cursor:pointer;font:inherit}
.tp-cs-model{color:var(--foreground);text-decoration:underline!important;text-underline-offset:3px}
.tp-cs-auto{padding:2px 7px!important;border:1px solid var(--border)!important;border-radius:999px;color:var(--muted-foreground)!important;font-size:11px!important}
.tp-cs-auto[aria-pressed="true"]{border-color:var(--primary)!important;color:var(--primary)!important;background:color-mix(in oklab,var(--primary) 10%,transparent)}
.tp-cs-picker{display:flex;flex-wrap:wrap;gap:4px;margin-top:2px;max-height:120px;overflow:auto}
.tp-cs-picker button{padding:4px 8px;border:1px solid var(--border);border-radius:6px;background:var(--background);color:var(--foreground);font-size:11px}
.tp-cs-picker button[aria-pressed="true"]{border-color:var(--primary);background:var(--accent)}
.tp-cs-meta.is-error{color:var(--destructive)}`;

  const injectStyle = () => {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = css;
    document.head.appendChild(style);
  };

  const api = async (path, options) => {
    const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `요청 실패 (${response.status})`);
    return body;
  };

  const openSession = (runId) => {
    window.history.pushState(null, "", `/runs/${encodeURIComponent(runId)}/live`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  };

  const goToLlmPage = () => {
    window.history.pushState(null, "", "/system/llm");
    window.dispatchEvent(new PopStateEvent("popstate"));
  };

  const refreshContext = async () => {
    try {
      const [providers, active, environments] = await Promise.all([
        api("/api/llm-providers"),
        api("/api/product/provider"),
        api("/api/environments"),
      ]);
      state.envMap = new Map(environments.map((item) => [item.name, item]));
      state.providers = Array.isArray(providers) ? providers.filter((item) => item.has_key !== false) : [];
      const activeProfile = Array.isArray(providers) ? providers.find((item) => item.model === active.model) : null;
      const picked = (active.has_key && activeProfile) || (Array.isArray(providers) ? providers.find((item) => item.has_key) : null);
      state.model = picked ? { model: picked.model, provider: picked.provider } : null;
    } catch {
      // Keep whatever we last knew; the composer still works once the next refresh succeeds.
    }
    render();
  };

  const currentEnvironment = () => {
    let name = "";
    try { name = localStorage.getItem(ENV_KEY) || ""; } catch { /* private window or blocked storage */ }
    return name && name !== "__all__" ? state.envMap.get(name) : null;
  };

  const submit = async () => {
    const text = state.text.trim();
    if (!text || state.busy) return;
    const environment = currentEnvironment();
    if (!state.model || !environment) return;
    state.busy = true;
    state.error = "";
    render();
    try {
      const result = await api("/api/runs/batch", {
        method: "POST",
        body: JSON.stringify({
          model: state.model.model, provider: state.model.provider, environment: environment.name,
          target_mode: "managed", run_profile: "assessment", approval_mode: state.approvalAuto ? "auto" : "manual", planner_mode: "single",
          max_steps: 40, timeout: 900, target_url: environment.base_url, initial_instruction: text,
          adhoc: { goal: text, assets: [environment.base_url], forbidden: [] },
        }),
      });
      state.text = "";
      openSession(result.run_id);
    } catch (error) {
      state.error = error.message;
    }
    state.busy = false;
    render();
  };

  const anchor = () => document.querySelector('aside[aria-label="Run 목록"]');

  const render = () => {
    const aside = anchor();
    if (!aside) return;
    let box = document.getElementById("tp-chatstart");
    if (!box) {
      box = document.createElement("div");
      box.id = "tp-chatstart";
      box.className = "tp-cs";
      box.innerHTML = `<div class="tp-cs-box"><textarea rows="1" data-text placeholder="무엇을 점검할까요? 예: 로그인 페이지의 무차별 대입 공격을 확인해줘" aria-label="점검 지시"></textarea><button type="button" class="tp-cs-send" data-send aria-label="시작"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="22" y1="2" x2="11" y2="13"></line><polygon points="22 2 15 22 11 13 2 9 22 2"></polygon></svg></button></div><div class="tp-cs-meta" data-meta></div>`;
      aside.insertBefore(box, aside.firstElementChild);
      const textarea = box.querySelector("[data-text]");
      textarea.addEventListener("input", () => {
        state.text = textarea.value;
        textarea.style.height = "auto";
        textarea.style.height = `${Math.min(96, textarea.scrollHeight)}px`;
        syncSendState();
      });
      textarea.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); submit(); }
      });
      box.querySelector("[data-send]").addEventListener("click", submit);
    }
    const textarea = box.querySelector("[data-text]");
    if (document.activeElement !== textarea) textarea.value = state.text;
    textarea.disabled = state.busy;
    syncSendState(box);
    const meta = box.querySelector("[data-meta]");
    const environment = currentEnvironment();
    if (state.error) {
      meta.className = "tp-cs-meta is-error";
      meta.textContent = state.error;
    } else if (!state.model) {
      meta.className = "tp-cs-meta";
      meta.innerHTML = "";
      meta.appendChild(document.createTextNode("모델이 설정되지 않았습니다 · "));
      const link = document.createElement("button");
      link.type = "button";
      link.textContent = "LLM 설정으로 이동";
      link.addEventListener("click", goToLlmPage);
      meta.appendChild(link);
    } else if (!environment) {
      meta.className = "tp-cs-meta";
      meta.textContent = "먼저 왼쪽 위에서 환경을 선택하세요";
    } else {
      meta.className = "tp-cs-meta";
      meta.replaceChildren();
      const model = document.createElement("button");
      model.type = "button";
      model.className = "tp-cs-model";
      model.textContent = state.busy ? "실행 중…" : state.model.model;
      model.title = "모델 변경";
      model.addEventListener("click", (event) => { event.stopPropagation(); state.modelOpen = !state.modelOpen; render(); });
      meta.append(document.createTextNode("모델 "), model, document.createTextNode(` · 대상 ${environment.display_name || environment.name}`));
      const auto = document.createElement("button");
      auto.type = "button";
      auto.className = "tp-cs-auto";
      auto.setAttribute("aria-pressed", String(state.approvalAuto));
      auto.textContent = state.approvalAuto ? "자동 허용" : "승인 필요";
      auto.title = "실행 중 승인 요청을 자동으로 허용할지 설정";
      auto.addEventListener("click", (event) => { event.stopPropagation(); state.approvalAuto = !state.approvalAuto; render(); });
      meta.append(auto);
      box.querySelector(".tp-cs-picker")?.remove();
      if (state.modelOpen && state.providers.length) {
        const picker = document.createElement("div");
        picker.className = "tp-cs-picker";
        for (const item of state.providers) {
          const choice = document.createElement("button");
          choice.type = "button";
          choice.setAttribute("aria-pressed", String(item.model === state.model.model));
          choice.textContent = item.model;
          choice.addEventListener("click", (event) => { event.stopPropagation(); state.model = { model: item.model, provider: item.provider }; state.modelOpen = false; render(); });
          picker.appendChild(choice);
        }
        box.appendChild(picker);
      }
    }
  };

  function syncSendState(box) {
    const root = box || document.getElementById("tp-chatstart");
    if (!root) return;
    const environment = currentEnvironment();
    root.querySelector("[data-send]").disabled = state.busy || !state.text.trim() || !state.model || !environment;
  }

  injectStyle();
  refreshContext();
  setInterval(refreshContext, REFRESH_MS);
  setInterval(() => { if (document.getElementById("tp-chatstart")) syncSendState(); }, 1000);
  new MutationObserver(() => { if (anchor() && !document.getElementById("tp-chatstart")) render(); }).observe(document.body, { childList: true, subtree: true });
})();
