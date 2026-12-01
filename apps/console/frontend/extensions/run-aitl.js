// AITL switch on the live Run page: hand real-time approvals to the AI judge, or take them back.
// A person still decides what the judge is unsure about or may break the ROE; this only controls who goes first.
(() => {
  "use strict";
  const STYLE_ID = "tp-aitl-style";
  const ROUTE = /^\/runs\/([0-9a-f]{32})\/live\/?$/;
  let state = { runId: null, aitl: null, supported: false, busy: false, error: "", timer: null };

  const css = `
.tp-aitl{display:inline-flex;align-items:center;gap:8px;height:32px;padding:0 12px;border:1px solid var(--border);border-radius:8px;background:var(--card);color:var(--foreground);font:inherit;font-size:13px;font-weight:500;cursor:pointer;margin-right:8px;transition:background-color .15s ease-out,border-color .15s ease-out}
.tp-aitl:hover:not(:disabled){background:var(--accent)}
.tp-aitl:disabled{opacity:.55;cursor:not-allowed}
.tp-aitl:focus-visible{outline:2px solid var(--ring);outline-offset:2px}
.tp-aitl-dot{width:8px;height:8px;border-radius:50%;border:1.5px solid var(--muted-foreground)}
.tp-aitl[aria-pressed="true"]{border-color:color-mix(in oklab,var(--foreground) 35%,var(--border))}
.tp-aitl[aria-pressed="true"] .tp-aitl-dot{background:var(--foreground);border-color:var(--foreground)}
.tp-aitl-state{color:var(--muted-foreground);font-weight:400}`;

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

  const refresh = async () => {
    if (!state.runId) return;
    try {
      const control = await api(`/api/runs/${state.runId}/control`);
      state.supported = !!control.supported;
      state.aitl = !!control.aitl;
      state.ended = ["completed", "failed", "stopped"].includes(control.status);
      state.error = "";
    } catch {
      state.supported = false;
    }
    render();
  };

  const toggle = async () => {
    if (state.busy) return;
    state.busy = true;
    state.error = "";
    render();
    try {
      const control = await api(`/api/runs/${state.runId}/aitl`, { method: "POST", body: JSON.stringify({ enabled: !state.aitl }) });
      state.aitl = !!control.aitl;
    } catch (error) {
      state.error = error.message;
    }
    state.busy = false;
    render();
  };

  // The button sits in the Run header, left of the "run again" action.
  const anchor = () => [...document.querySelectorAll("header button, main button, button")].find((b) => b.textContent.trim() === "같은 설정으로 다시");

  const render = () => {
    const existing = document.getElementById("tp-aitl");
    if (!state.runId || !state.supported) {
      existing?.remove();
      return;
    }
    const host = anchor();
    if (!host) return;
    let button = existing;
    if (!button) {
      button = document.createElement("button");
      button.id = "tp-aitl";
      button.type = "button";
      button.className = "tp-aitl";
      button.addEventListener("click", toggle);
    }
    if (button.nextSibling !== host) host.parentNode.insertBefore(button, host);
    button.setAttribute("aria-pressed", String(!!state.aitl));
    button.disabled = state.busy || !!state.ended;
    button.title = state.error
      || (state.aitl ? "자동 승인 켜짐: AI가 먼저 판정하고, ROE를 어길 수 있거나 불확실한 행동만 사람에게 옵니다." : "자동 승인 꺼짐: 모든 승인을 사람이 직접 판정합니다.");
    button.innerHTML = `<i class="tp-aitl-dot"></i>자동 승인<span class="tp-aitl-state">${state.error ? "오류" : state.aitl ? "켜짐" : "꺼짐"}</span>`;
  };

  const route = () => {
    const match = ROUTE.exec(location.pathname);
    const runId = match ? match[1] : null;
    if (runId === state.runId) return;
    clearInterval(state.timer);
    state = { runId, aitl: null, supported: false, busy: false, error: "", timer: null };
    document.getElementById("tp-aitl")?.remove();
    if (!runId) return;
    refresh();
    state.timer = setInterval(refresh, 3000);
  };

  injectStyle();
  route();
  // The app routes without reloads and re-renders its header, so keep the button attached.
  new MutationObserver(() => { route(); if (state.runId && state.supported && !document.getElementById("tp-aitl")) render(); }).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", route);
})();
