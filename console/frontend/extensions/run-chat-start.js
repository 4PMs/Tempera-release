// "빠른 Run": creates a draft Run (reserved target + model, agent not yet launched) and jumps straight to its real
// live-run page. That page already renders a draft run's idle state correctly and carries its own, already-built
// "에이전트에게 지시" composer — the first message typed there is what actually starts the agent (POST
// /api/runs/{id}/prompts). No separate chat UI belongs here: building one would only ever be a worse copy of it.
(() => {
  "use strict";
  const ENV_KEY = "tempera-target-environment";
  const TOAST_ID = "tp-quickrun-toast";

  const api = async (path, options) => {
    const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `요청 실패 (${response.status})`);
    return body;
  };

  const toast = (message) => {
    document.getElementById(TOAST_ID)?.remove();
    const node = document.createElement("div");
    node.id = TOAST_ID;
    node.textContent = message;
    Object.assign(node.style, {
      position: "fixed", right: "16px", bottom: "16px", zIndex: 50,
      background: "var(--destructive)", color: "var(--destructive-foreground, #fff)",
      font: "13px/1.4 inherit", padding: "10px 14px", borderRadius: "8px",
      boxShadow: "0 4px 16px rgba(0,0,0,.2)", maxWidth: "320px",
    });
    document.body.appendChild(node);
    setTimeout(() => node.remove(), 4000);
  };

  const resolveContext = async () => {
    const [providers, active, environments] = await Promise.all([
      api("/api/llm-providers"), api("/api/product/provider"), api("/api/environments"),
    ]);
    const activeProfile = Array.isArray(providers) ? providers.find((item) => item.model === active.model) : null;
    const picked = (active.has_key && activeProfile) || (Array.isArray(providers) ? providers.find((item) => item.has_key) : null);
    const model = picked ? { model: picked.model, provider: picked.provider } : null;
    const storedEnv = (() => { try { return localStorage.getItem(ENV_KEY) || ""; } catch { return ""; } })();
    const environment = environments.find((item) => item.name === storedEnv) || environments[0] || null;
    return { model, environment };
  };

  const startQuickRun = async () => {
    let model, environment;
    try {
      ({ model, environment } = await resolveContext());
    } catch (error) {
      toast(`환경/모델 정보를 불러오지 못했습니다 · ${error.message}`);
      return;
    }
    if (!model) { toast("모델이 설정되지 않았습니다 · LLM 페이지에서 먼저 등록하세요"); return; }
    if (!environment) { toast("등록된 환경이 없습니다 · 환경을 먼저 추가하세요"); return; }
    try {
      const result = await api("/api/runs/draft", {
        method: "POST",
        body: JSON.stringify({
          model: model.model, provider: model.provider, environment: environment.name,
          target_mode: "managed", run_profile: "assessment", approval_mode: "auto", planner_mode: "single",
          autonomous_unbounded: true,
          parallel_workers: 4,
          // ARTEX-style "auto" intensity (the real 새 Run form's own default): no step cap, no token budget,
          // no timeout — the run proceeds until the agent itself concludes, not until a fixed ceiling is hit.
          target_url: environment.base_url,
        }),
      });
      window.history.pushState(null, "", `/runs/${encodeURIComponent(result.run_id)}/live`);
      window.dispatchEvent(new PopStateEvent("popstate"));
    } catch (error) {
      toast(`시작하지 못했습니다 · ${error.message}`);
    }
  };

  const findNewRunButton = () => [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "새 Run");
  const findNewRunDiv = () => {
    const button = findNewRunButton();
    return button ? button.closest(".shrink-0") || button.parentElement : null;
  };

  const attach = () => {
    const anchor = findNewRunDiv();
    if (!anchor || document.getElementById("tp-quickrun-btn")) return;
    const wrap = document.createElement("div");
    wrap.id = "tp-quickrun-btn";
    wrap.className = "shrink-0";
    wrap.style.marginTop = "8px";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "tp-qr-btn";
    button.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2 3 14h7l-1 8 10-12h-7l1-8z"/></svg><span>빠른 Run</span>`;
    button.addEventListener("click", startQuickRun);
    wrap.appendChild(button);
    anchor.after(wrap);
  };

  if (!document.getElementById("tp-quickrun-style")) {
    const style = document.createElement("style");
    style.id = "tp-quickrun-style";
    style.textContent = `.tp-qr-btn{display:inline-flex;width:100%;align-items:center;justify-content:center;gap:6px;height:30px;padding:0 12px;border:1px solid transparent;border-radius:8px;background:var(--primary);color:var(--primary-foreground);font:inherit;font-size:13px;font-weight:500;cursor:pointer;transition:filter .15s ease-out}.tp-qr-btn:hover{filter:brightness(.95)}`;
    document.head.appendChild(style);
  }
  // A draft Run's model is chosen here, above its composer, before the first instruction starts the agent. The backend
  // fixes a Run's model when the draft is created, so switching reserves a new draft with the same environment and
  // removes the old one.
  const MODEL_ID = "tp-draft-model";
  const runIdFromPath = () => {
    const match = location.pathname.match(/^\/runs\/([0-9a-f]{32})\/live/);
    return match ? match[1] : "";
  };

  const switchDraftModel = async (run, picked) => {
    const environments = await api("/api/environments");
    const environment = environments.find((item) => item.name === run.environment) || environments[0];
    if (!environment) throw new Error("등록된 환경이 없습니다");
    const result = await api("/api/runs/draft", {
      method: "POST",
      body: JSON.stringify({
        model: picked.model, provider: picked.provider, environment: environment.name,
        target_mode: "managed", run_profile: "assessment", approval_mode: "auto", planner_mode: "single",
        autonomous_unbounded: true, parallel_workers: 4, target_url: environment.base_url,
      }),
    });
    await fetch(`/api/runs/${encodeURIComponent(run.run_id)}`, { method: "DELETE" }).catch(() => {});
    window.history.pushState(null, "", `/runs/${encodeURIComponent(result.run_id)}/live`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  };

  let modelPending = "";
  const startedRuns = new Set();
  let modelTimer = null;
  const attachModelPicker = async () => {
    const runId = runIdFromPath();
    const existing = document.getElementById(MODEL_ID);
    if (!runId) { existing?.remove(); return; }
    if (startedRuns.has(runId) || existing?.dataset.runId === runId || modelPending === runId) return;
    existing?.remove();
    const textarea = document.querySelector("textarea");
    const box = textarea?.closest("div.rounded-lg, div.rounded-xl") || textarea?.parentElement;
    if (!box || !box.parentElement) return;
    modelPending = runId;
    try {
      const [run, providers] = await Promise.all([api(`/api/runs/${runId}/summary`), api("/api/llm-providers")]);
      if (run.status !== "draft") { startedRuns.add(runId); return; }
      if (runIdFromPath() !== runId || document.getElementById(MODEL_ID)) return;
      const choices = (Array.isArray(providers) ? providers : []).filter((item) => item.has_key);
      if (!choices.length) return;
      const wrap = document.createElement("div");
      wrap.id = MODEL_ID;
      wrap.dataset.runId = runId;
      wrap.style.cssText = "display:flex;align-items:center;gap:8px;padding:0 16px 8px;font-size:12px;color:var(--muted-foreground)";
      const label = document.createElement("label");
      label.textContent = "모델";
      const select = document.createElement("select");
      select.setAttribute("aria-label", "모델 선택");
      select.style.cssText = "height:28px;padding:0 8px;border:1px solid var(--input);border-radius:6px;background:var(--background);color:var(--foreground);font:inherit;font-size:12px";
      for (const item of choices) {
        const option = document.createElement("option");
        option.value = String(item.id);
        option.textContent = item.model;
        select.appendChild(option);
      }
      const current = choices.find((item) => item.model === run.model);
      if (current) select.value = String(current.id);
      select.addEventListener("change", async () => {
        const picked = choices.find((item) => String(item.id) === select.value);
        if (!picked || picked.model === run.model) return;
        select.disabled = true;
        try {
          await switchDraftModel(run, picked);
        } catch (error) {
          select.disabled = false;
          if (current) select.value = String(current.id);
          toast(`모델을 바꾸지 못했습니다 · ${error.message}`);
        }
      });
      wrap.append(label, select);
      // Sit just above the composer card (box), as a sibling of it.
      box.parentElement.insertBefore(wrap, box);
      // Once the first instruction starts the agent the model is fixed: take the picker away.
      clearInterval(modelTimer);
      modelTimer = setInterval(async () => {
        try {
          const latest = await api(`/api/runs/${runId}/summary`);
          if (latest.status === "draft" && runIdFromPath() === runId) return;
          if (latest.status !== "draft") startedRuns.add(runId);
        } catch { return; }
        clearInterval(modelTimer);
        document.getElementById(MODEL_ID)?.remove();
      }, 1500);
    } catch {
      // The picker is optional; the composer still works without it.
    } finally {
      modelPending = "";
    }
  };

  attach();
  void attachModelPicker();
  new MutationObserver(() => { attach(); void attachModelPicker(); }).observe(document.body, { childList: true, subtree: true });
})();
