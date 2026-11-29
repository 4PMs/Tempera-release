// LLM page (/system/llm). The app router renders an empty <main> for the `llm`
// route and hands it to TemperaLlm.mount(); everything inside is built here with
// the console's own theme tokens, so it follows light/dark like every other page.
(() => {
  "use strict";

  const PROVIDERS = [
    ["deepseek", "DeepSeek"],
    ["openai", "OpenAI"],
    ["openai-responses", "OpenAI Responses"],
    ["openai-compatible", "OpenAI-compatible"],
    ["anthropic", "Anthropic"],
    ["ollama", "Ollama"],
    ["bedrock-gateway", "Bedrock gateway"],
  ];
  const providerName = (id) => (PROVIDERS.find(([value]) => value === id) || [id, id])[1];
  const BASE_HINTS = {
    deepseek: "https://api.deepseek.com/v1",
    openai: "https://api.openai.com/v1",
    ollama: "http://127.0.0.1:11434/v1",
  };

  const ICONS = {
    plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
    refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
    star: '<path d="M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z"/>',
    trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><path d="M10 11v6"/><path d="M14 11v6"/>',
    close: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    plug: '<path d="M12 22v-5"/><path d="M9 8V2"/><path d="M15 8V2"/><path d="M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z"/>',
  };
  const icon = (name, size = 16, fill = false) =>
    `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="${fill ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>`;

  const esc = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  const CSS = `
.tpllm{display:flex;flex-direction:column;gap:12px;width:100%;max-width:1440px;margin:0 auto;padding:16px 24px 32px;color:var(--foreground);font-size:14px;line-height:20px}
.tpllm *{box-sizing:border-box}
.tpllm-tabs{display:flex;gap:4px;border-bottom:1px solid var(--border)}
.tpllm-tab{position:relative;height:40px;padding:0 12px;border:0;background:transparent;color:var(--muted-foreground);font:inherit;font-weight:500;cursor:default}
.tpllm-tab.is-on{color:var(--foreground)}
.tpllm-tab.is-on::after{content:"";position:absolute;left:0;right:0;bottom:-1px;height:2px;border-radius:2px;background:var(--primary)}
.tpllm-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.tpllm-search{position:relative;width:260px;max-width:100%}
.tpllm-search svg{position:absolute;left:10px;top:8px;color:var(--muted-foreground);pointer-events:none}
.tpllm-search .tpllm-field{padding-left:32px}
.tpllm-bar .tpllm-field{height:32px}
.tpllm-bar select.tpllm-field{width:176px;appearance:none;padding-right:32px;background-repeat:no-repeat;background-position:right 10px center;background-size:16px;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23888' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E")}
.tpllm-spacer{flex:1}
.tpllm-btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;height:32px;padding:0 12px;border:1px solid transparent;border-radius:8px;background:transparent;color:var(--foreground);font:inherit;font-weight:500;cursor:pointer;transition:background-color .15s ease-out,border-color .15s ease-out,color .15s ease-out}
.tpllm-btn:hover:not(:disabled){background:var(--accent)}
.tpllm-btn:disabled{opacity:.5;cursor:not-allowed}
.tpllm-btn[hidden]{display:none}
.tpllm-btn:focus-visible,.tpllm-card:focus-visible,.tpllm-field:focus-visible{outline:2px solid var(--ring);outline-offset:2px}
.tpllm-btn.is-outline{border-color:var(--border);background:var(--card)}
.tpllm-btn.is-primary{background:var(--primary);border-color:var(--primary);color:var(--primary-foreground)}
.tpllm-btn.is-primary:hover:not(:disabled){background:var(--primary);filter:brightness(.94)}
.tpllm-btn.is-icon{width:32px;padding:0}
.tpllm-btn.is-sm{height:28px;padding:0 8px;font-size:13px}
.tpllm-btn.is-sm.is-icon{width:28px;padding:0}
.tpllm-btn.is-danger{color:var(--destructive)}
.tpllm-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:16px}
.tpllm-card{display:flex;flex-direction:column;gap:12px;padding:16px;border:1px solid var(--border);border-radius:12px;background:var(--card);cursor:pointer;outline:none;transition:border-color .15s ease-out}
.tpllm-card:hover{border-color:color-mix(in oklab,var(--foreground) 28%,var(--border))}
.tpllm-top{display:flex;align-items:center;gap:12px;min-width:0}
.tpllm-tile{display:grid;flex:none;place-items:center;width:40px;height:40px;border:1px solid var(--border);border-radius:8px;background:var(--background);color:var(--foreground);font-weight:600;font-size:15px}
.tpllm-logo{display:block;width:24px;height:24px;object-fit:contain}
.dark .tpllm-logo.is-mono{filter:invert(1)}
.tpllm-main{min-width:0;flex:1}
.tpllm-name{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font:600 14px/20px ui-monospace,SFMono-Regular,Menlo,monospace}
.tpllm-sub{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--muted-foreground);font-size:13px;line-height:20px}
.tpllm-desc{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--muted-foreground);font:13px/20px ui-monospace,SFMono-Regular,Menlo,monospace}
.tpllm-foot{display:flex;align-items:center;gap:8px;min-height:28px;color:var(--muted-foreground);font-size:13px}
.tpllm-state{display:inline-flex;align-items:center;gap:8px;color:var(--foreground)}
.tpllm-state.is-idle{color:var(--muted-foreground)}
.tpllm-dot{width:8px;height:8px;border-radius:50%;border:1.5px solid var(--muted-foreground)}
.tpllm-state:not(.is-idle) .tpllm-dot{background:var(--foreground);border-color:var(--foreground)}
.tpllm-key{margin-left:auto}
.tpllm-key.is-missing{color:var(--destructive)}
.tpllm-empty{grid-column:1/-1;padding:48px 24px;border:1px dashed var(--border);border-radius:12px;text-align:center;color:var(--muted-foreground)}
.tpllm-empty strong{display:block;margin-bottom:4px;color:var(--foreground);font-weight:500}
.tpllm-error{padding:12px 16px;border:1px solid color-mix(in oklab,var(--destructive) 40%,var(--border));border-radius:8px;color:var(--destructive)}
.tpllm-skel{height:132px;border:1px solid var(--border);border-radius:12px;background:var(--accent);opacity:.5}
.tpllm-scrim{position:fixed;inset:0;z-index:60;background:rgba(0,0,0,.4);animation:tpllm-fade .15s ease-out}
.tpllm-sheet{position:fixed;top:0;right:0;bottom:0;z-index:61;display:flex;flex-direction:column;width:min(440px,100vw);border-left:1px solid var(--border);background:var(--card);color:var(--foreground);box-shadow:0 8px 32px rgba(0,0,0,.18);animation:tpllm-slide .2s cubic-bezier(.2,.8,.2,1)}
.tpllm-sheet header{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;padding:20px 24px 16px;border-bottom:1px solid var(--border)}
.tpllm-sheet h2{margin:0;font-size:16px;line-height:24px;font-weight:600}
.tpllm-sheet header p{margin:4px 0 0;color:var(--muted-foreground);font-size:12px;line-height:16px}
.tpllm-sheet form{display:flex;flex:1;flex-direction:column;min-height:0}
.tpllm-fields{display:grid;flex:1;align-content:start;gap:16px;padding:20px 24px;overflow-y:auto}
.tpllm-label{display:grid;gap:8px;font-weight:500}
.tpllm-label small{color:var(--muted-foreground);font-size:12px;line-height:16px;font-weight:400}
.tpllm-field{width:100%;height:36px;padding:0 12px;border:1px solid var(--input);border-radius:8px;background:var(--background);color:var(--foreground);font:inherit}
.tpllm-field.is-mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px}
.tpllm-status{min-height:20px;margin:0;color:var(--muted-foreground);font-size:12px;line-height:20px}
.tpllm-status.is-error{color:var(--destructive)}
.tpllm-status.is-ok{color:#12a06a}
.tpllm-sheet footer{display:flex;justify-content:flex-end;gap:8px;padding:16px 24px;border-top:1px solid var(--border)}
.tpllm-dialog{position:fixed;top:50%;left:50%;z-index:61;width:min(400px,calc(100vw - 32px));padding:20px;border:1px solid var(--border);border-radius:12px;background:var(--card);color:var(--foreground);box-shadow:0 8px 32px rgba(0,0,0,.18);transform:translate(-50%,-50%)}
.tpllm-dialog h2{margin:0;font-size:16px;line-height:24px;font-weight:600}
.tpllm-dialog p{margin:8px 0 0;color:var(--muted-foreground)}
.tpllm-dialog footer{display:flex;justify-content:flex-end;gap:8px;margin-top:20px}
.tpllm-btn.is-solid-danger,.tpllm-btn.is-solid-danger:hover:not(:disabled){background:var(--destructive);border-color:var(--destructive);color:#fff}
.tpllm-toast{position:fixed;right:24px;bottom:24px;z-index:70;max-width:360px;padding:12px 16px;border:1px solid var(--border);border-radius:8px;background:var(--card);color:var(--foreground);box-shadow:0 8px 24px rgba(0,0,0,.14);animation:tpllm-fade .15s ease-out}
@keyframes tpllm-fade{from{opacity:0}to{opacity:1}}
@keyframes tpllm-slide{from{transform:translateX(16px);opacity:0}to{transform:none;opacity:1}}
@media (max-width:640px){.tpllm{padding:16px}}
@media (prefers-reduced-motion:reduce){.tpllm-sheet,.tpllm-scrim,.tpllm-toast{animation:none}}
`;

  const ensureStyle = () => {
    if (document.getElementById("tpllm-style")) return;
    const style = document.createElement("style");
    style.id = "tpllm-style";
    style.textContent = CSS;
    document.head.appendChild(style);
  };

  const api = async (path, init = {}) => {
    const response = await fetch(path, { credentials: "include", cache: "no-store", ...init });
    if (response.status === 204) return null;
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = body && body.detail;
      throw new Error(typeof detail === "string" ? detail : `요청 실패 (HTTP ${response.status})`);
    }
    return body;
  };
  const json = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

  let root = null;
  let state = { profiles: [], activeModel: "", loading: true, error: "" };
  let overlay = null;
  let toastTimer = 0;

  const toast = (message) => {
    document.querySelector(".tpllm-toast")?.remove();
    const el = document.createElement("div");
    el.className = "tpllm-toast";
    el.setAttribute("role", "status");
    el.textContent = message;
    document.body.appendChild(el);
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.remove(), 3200);
  };

  const closeOverlay = () => {
    overlay?.remove();
    overlay = null;
    document.removeEventListener("keydown", onKey, true);
  };
  const onKey = (event) => {
    if (event.key === "Escape") { event.stopPropagation(); closeOverlay(); }
  };
  const openOverlay = (...nodes) => {
    closeOverlay();
    overlay = document.createElement("div");
    const scrim = document.createElement("div");
    scrim.className = "tpllm-scrim";
    scrim.addEventListener("click", closeOverlay);
    overlay.append(scrim, ...nodes);
    document.body.appendChild(overlay);
    document.addEventListener("keydown", onKey, true);
  };

  ICONS.search = '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>';
  let query = "";
  let providerFilter = "all";

  // Same logo set the rest of the console uses (/model-logos). The model and endpoint
  // decide first: a DeepSeek model behind an OpenAI-compatible provider is still DeepSeek.
  const LOGOS = [
    [/deepseek/i, "deepseek"],
    [/claude|anthropic/i, "claude"],
    [/gemini|google/i, "gemini"],
    [/glm|zhipu/i, "zhipu"],
    [/^(gpt|chatgpt|codex|o[134](-|$))|openai/i, "openai"],
  ];
  const logoFor = (profile) => {
    for (const text of [`${profile.model} ${profile.base_url || ""}`, profile.provider || ""]) {
      const hit = LOGOS.find(([pattern]) => pattern.test(text));
      if (hit) return hit[1];
    }
    return null;
  };

  const cardHtml = (profile) => {
    const active = profile.model === state.activeModel;
    return `<article class="tpllm-card" role="button" tabindex="0" data-edit="${profile.id}" aria-label="${esc(profile.model)} 편집">
      <div class="tpllm-top">
        <span class="tpllm-tile" aria-hidden="true">${logoFor(profile) ? `<img class="tpllm-logo${logoFor(profile) === "openai" ? " is-mono" : ""}" src="/model-logos/${logoFor(profile)}.png" alt="" width="24" height="24" loading="lazy">` : esc(providerName(profile.provider).charAt(0).toUpperCase())}</span>
        <div class="tpllm-main"><span class="tpllm-name">${esc(profile.model)}</span><span class="tpllm-sub">${esc(providerName(profile.provider))}</span></div>
      </div>
      <div class="tpllm-desc">${profile.base_url ? esc(profile.base_url) : "기본 주소"}</div>
      <div class="tpllm-foot">
        <span class="tpllm-state${active ? "" : " is-idle"}"><i class="tpllm-dot"></i>${active ? "사용 중" : "대기"}</span>
        <span class="tpllm-key${profile.has_key ? "" : " is-missing"}">${profile.has_key ? "키 등록됨" : "키 없음"}</span>
        <button type="button" class="tpllm-btn is-sm" data-activate="${profile.id}" ${active ? "hidden" : ""}>사용 지정</button>
        <button type="button" class="tpllm-btn is-sm is-icon is-danger" data-delete="${profile.id}" aria-label="${esc(profile.model)} 삭제" title="${active ? "사용 중인 모델은 삭제할 수 없습니다" : "삭제"}" ${active ? "disabled" : ""}>${icon("trash")}</button>
      </div>
    </article>`;
  };

  const visibleProfiles = () => {
    const q = query.trim().toLowerCase();
    return state.profiles.filter((p) => (providerFilter === "all" || p.provider === providerFilter) && (!q || `${p.model} ${p.provider} ${p.base_url || ""}`.toLowerCase().includes(q)));
  };

  const renderBody = () => {
    const body = root && root.querySelector("[data-body]");
    if (!body) return;
    const { profiles, loading, error } = state;
    const shown = visibleProfiles();
    if (error) body.innerHTML = `<div class="tpllm-error" role="alert">${esc(error)}</div>`;
    else if (loading && !profiles.length) body.innerHTML = `<div class="tpllm-grid" aria-busy="true"><div class="tpllm-skel"></div><div class="tpllm-skel"></div><div class="tpllm-skel"></div></div>`;
    else if (!profiles.length) body.innerHTML = `<div class="tpllm-grid"><div class="tpllm-empty"><strong>등록된 모델이 없습니다</strong>오른쪽 위 ‘모델 추가’에서 첫 모델을 등록하세요</div></div>`;
    else if (!shown.length) body.innerHTML = `<div class="tpllm-grid"><div class="tpllm-empty">조건에 맞는 모델이 없습니다</div></div>`;
    else body.innerHTML = `<div class="tpllm-grid">${shown.map(cardHtml).join("")}</div>`;
  };

  // The shell (tabs + toolbar) is built once so typing in the search box keeps focus.
  const render = () => {
    if (!root) return;
    if (!root.querySelector(".tpllm")) {
      root.innerHTML = `<div class="tpllm">
        <div class="tpllm-tabs" role="tablist"><button type="button" class="tpllm-tab is-on" role="tab" aria-selected="true">모델 프로필</button></div>
        <div class="tpllm-bar">
          <label class="tpllm-search">${icon("search")}<input class="tpllm-field" data-search type="search" placeholder="모델 검색" aria-label="모델 검색" autocomplete="off"></label>
          <select class="tpllm-field" data-filter aria-label="Provider 필터"><option value="all">모든 Provider</option>${PROVIDERS.map(([value, label]) => `<option value="${value}">${label}</option>`).join("")}</select>
          <span class="tpllm-spacer"></span>
          <button type="button" class="tpllm-btn is-icon" data-refresh aria-label="새로고침" title="새로고침">${icon("refresh")}</button>
          <button type="button" class="tpllm-btn is-primary" data-add>모델 추가</button>
        </div>
        <div data-body></div>
      </div>`;
      const search = root.querySelector("[data-search]");
      search.addEventListener("input", () => { query = search.value; renderBody(); });
      const filter = root.querySelector("[data-filter]");
      filter.addEventListener("change", () => { providerFilter = filter.value; renderBody(); });
    }
    renderBody();
  };

  const load = async () => {
    state.loading = true;
    try {
      const [profiles, active] = await Promise.all([
        api("/api/llm-providers"),
        api("/api/product/provider").catch(() => ({})),
      ]);
      state = { profiles: Array.isArray(profiles) ? profiles : [], activeModel: (active && active.model) || "", loading: false, error: "" };
    } catch (error) {
      state = { ...state, loading: false, error: error.message || "모델 목록을 불러오지 못했습니다" };
    }
    render();
  };

  const openEditor = (profile) => {
    const sheet = document.createElement("aside");
    sheet.className = "tpllm-sheet";
    sheet.setAttribute("role", "dialog");
    sheet.setAttribute("aria-modal", "true");
    sheet.setAttribute("aria-label", profile ? "모델 편집" : "모델 추가");
    const keyLabel = profile?.has_key ? "API 키" : "API 키 *";
    sheet.innerHTML = `<header>
        <div><h2>${profile ? "모델 편집" : "모델 추가"}</h2><p>${profile ? "저장하면 사용 중인 모델도 바로 반영됩니다" : "추가한 모델은 이후 모든 Run에서 쓸 수 있습니다"}</p></div>
        <button type="button" class="tpllm-btn is-icon is-outline" data-close aria-label="닫기">${icon("close")}</button>
      </header>
      <form novalidate>
        <div class="tpllm-fields">
          <label class="tpllm-label">Provider<select class="tpllm-field" name="provider">${PROVIDERS.map(([value, label]) => `<option value="${value}"${(profile?.provider || "deepseek") === value ? " selected" : ""}>${label}</option>`).join("")}</select></label>
          <label class="tpllm-label">모델 *<input class="tpllm-field is-mono" name="model" autocomplete="off" value="${esc(profile?.model || "")}" placeholder="deepseek-chat"></label>
          <label class="tpllm-label">Base URL<input class="tpllm-field is-mono" name="base_url" autocomplete="off" value="${esc(profile?.base_url || "")}" placeholder="${esc(BASE_HINTS[profile?.provider || "deepseek"] || "https://")}"></label>
          <label class="tpllm-label">${keyLabel}<input class="tpllm-field is-mono" name="api_key" type="password" autocomplete="off" placeholder="${profile?.has_key ? "저장된 키 유지 (바꿀 때만 입력)" : "API 키"}"><small>키는 서버에 암호화되어 저장되고 화면에는 다시 표시되지 않습니다</small></label>
          <p class="tpllm-status" data-status role="status"></p>
        </div>
        <footer>
          <button type="button" class="tpllm-btn is-outline" data-test>${icon("plug")}연결 테스트</button>
          <button type="submit" class="tpllm-btn is-primary" data-save>저장</button>
        </footer>
      </form>`;
    openOverlay(sheet);
    const form = sheet.querySelector("form");
    const statusEl = sheet.querySelector("[data-status]");
    const values = () => Object.fromEntries(new FormData(form).entries());
    const say = (message, kind = "") => { statusEl.textContent = message; statusEl.className = `tpllm-status${kind ? ` is-${kind}` : ""}`; };

    sheet.querySelector("[data-close]").addEventListener("click", closeOverlay);
    form.elements.provider.addEventListener("change", (event) => {
      const input = form.elements.base_url;
      input.placeholder = BASE_HINTS[event.target.value] || "https://";
    });
    sheet.querySelector("[data-test]").addEventListener("click", async (event) => {
      const value = values();
      if (!value.base_url.trim()) return say("연결을 테스트하려면 Base URL을 입력하세요", "error");
      event.currentTarget.disabled = true;
      say("연결 확인 중…");
      try {
        await api("/api/llm-providers/test", json("POST", { provider: value.provider, model: value.model.trim() || "-", base_url: value.base_url.trim(), api_key: value.api_key || null }));
        say("연결되었습니다", "ok");
      } catch (error) {
        say(error.message || "연결하지 못했습니다", "error");
      } finally {
        event.currentTarget.disabled = false;
      }
    });
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const value = values();
      if (!value.model.trim()) return say("모델 이름을 입력하세요", "error");
      if (!profile?.has_key && !value.api_key.trim()) return say("API 키를 입력하세요", "error");
      const save = sheet.querySelector("[data-save]");
      save.disabled = true;
      say("저장 중…");
      const payload = { provider: value.provider, model: value.model.trim(), base_url: value.base_url.trim() || null, api_key: value.api_key.trim() || null };
      try {
        if (profile) await api(`/api/llm-providers/${profile.id}`, json("PUT", payload));
        else await api("/api/llm-providers", json("POST", payload));
        // Renaming the active model must keep it active, or Runs would silently fall back.
        if (profile && profile.model === state.activeModel) await api(`/api/llm-providers/${profile.id}/activate`, { method: "POST" });
        closeOverlay();
        toast(profile ? "모델을 저장했습니다" : "모델을 추가했습니다");
        await load();
      } catch (error) {
        say(error.message || "저장하지 못했습니다", "error");
        save.disabled = false;
      }
    });
    form.elements.model.focus();
  };

  const confirmDelete = (profile) => {
    const dialog = document.createElement("div");
    dialog.className = "tpllm-dialog";
    dialog.setAttribute("role", "alertdialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.innerHTML = `<h2>모델 삭제</h2><p><code>${esc(profile.model)}</code> 모델을 삭제할까요?</p><footer><button type="button" class="tpllm-btn is-outline" data-cancel>취소</button><button type="button" class="tpllm-btn is-solid-danger" data-confirm>삭제</button></footer>`;
    openOverlay(dialog);
    dialog.querySelector("[data-cancel]").addEventListener("click", closeOverlay);
    dialog.querySelector("[data-confirm]").addEventListener("click", async () => {
      try {
        await api(`/api/llm-providers/${profile.id}`, { method: "DELETE" });
        closeOverlay();
        toast("모델을 삭제했습니다");
        await load();
      } catch (error) {
        closeOverlay();
        toast(error.message || "삭제하지 못했습니다");
      }
    });
    dialog.querySelector("[data-cancel]").focus();
  };

  const activate = async (profile) => {
    try {
      await api(`/api/llm-providers/${profile.id}/activate`, { method: "POST" });
      toast(`${profile.model} 모델을 사용합니다`);
      await load();
    } catch (error) {
      toast(error.message || "사용 지정하지 못했습니다");
    }
  };

  const find = (id) => state.profiles.find((profile) => profile.id === Number(id));
  const onClick = (event) => {
    const target = event.target.closest("[data-refresh],[data-add],[data-activate],[data-delete],[data-edit]");
    if (!target) return;
    if (target.hasAttribute("data-refresh")) return void load();
    if (target.hasAttribute("data-add")) return openEditor(null);
    if (target.hasAttribute("data-activate")) { event.stopPropagation(); const p = find(target.dataset.activate); return p && void activate(p); }
    if (target.hasAttribute("data-delete")) { event.stopPropagation(); const p = find(target.dataset.delete); return p && confirmDelete(p); }
    const p = find(target.dataset.edit);
    if (p) openEditor(p);
  };
  const onCardKey = (event) => {
    if (event.target.matches("[data-edit]") && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      const p = find(event.target.dataset.edit);
      if (p) openEditor(p);
    }
  };

  window.TemperaLlm = {
    mount(element) {
      ensureStyle();
      root = element;
      root.style.padding = "0";
      root.addEventListener("click", onClick);
      root.addEventListener("keydown", onCardKey);
      state = { ...state, loading: true, error: "" };
      render();
      void load();
    },
    unmount(element) {
      if (root !== element) return;
      root.removeEventListener("click", onClick);
      root.removeEventListener("keydown", onCardKey);
      closeOverlay();
      root = null;
    },
  };
})();
