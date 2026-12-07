(() => {
  "use strict";
  const providers = [["deepseek", "DeepSeek"], ["anthropic", "Anthropic"], ["openai", "OpenAI (Chat Completions)"], ["openai-responses", "OpenAI (Responses API)"], ["openai-compatible", "Custom OpenAI-compatible"], ["ollama", "Ollama (local, no key needed)"], ["bedrock-gateway", "Bedrock gateway"]];
  const field = "h-10 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring";
  let modal = null;
  const close = () => { modal?.remove(); modal = null; };
  const input = (label, name, placeholder, type = "text") => `<label class="grid gap-1.5 text-sm"><span>${label}</span><input name="${name}" type="${type}" placeholder="${placeholder}" class="${field}" autocomplete="off" /></label>`;
  const open = () => {
    close();
    const el = document.createElement("div");
    el.className = "fixed inset-0 z-[100] flex items-center justify-center bg-black/40 p-4";
    el.innerHTML = `<section class="flex max-h-[calc(100dvh-2rem)] w-full max-w-2xl flex-col overflow-hidden rounded-lg border border-border bg-card shadow-xl"><header class="flex items-center justify-between border-b border-border px-5 py-4"><h2 class="m-0 text-lg font-semibold">모델 관리</h2><button type="button" data-close class="text-2xl leading-none text-muted-foreground">×</button></header><section class="border-b border-border px-5 py-3"><h3 class="mb-2 text-sm font-semibold">등록된 모델</h3><div data-saved class="max-h-40 space-y-2 overflow-y-auto text-sm text-muted-foreground">불러오는 중…</div></section><form data-form class="min-h-0 overflow-y-auto px-5 py-4"><h3 class="mb-2 text-sm font-semibold">새 모델 추가</h3><p class="mb-4 text-sm text-muted-foreground">저장한 모델 프로필은 이후 Run에서도 사용할 수 있습니다.</p><div class="grid gap-4 sm:grid-cols-2">${input("이름", "name", "예: OpenAI production")}<label class="grid gap-1.5 text-sm"><span>포맷</span><select name="format" class="${field}">${providers.map(([v, t]) => `<option value="${v}">${t}</option>`).join("")}</select></label>${input("모델 *", "model", "예: gpt-4.1")}${input("API 키", "api_key", "필요한 경우 입력", "password")}</div><div class="mt-4 grid gap-4">${input("Base URL (선택)", "base_url", "https://api.openai.com/v1")}${input("Proxy (선택)", "proxy", "http://127.0.0.1:8080 또는 socks5://user:pass@host:port")}${input("Custom session header (선택)", "session_header", "예: x-session-id")}${input("Custom User-Agent (선택)", "user_agent", "예: tempera-agent/1.0")}</div><div class="mt-4 grid gap-3 rounded-md border border-border p-3 text-sm"><label class="flex items-center justify-between gap-4"><span>Streaming output</span><input name="streaming" type="checkbox" checked class="size-4" /></label><label class="grid gap-1.5"><span>Output cap · max tokens</span><input name="max_tokens" type="number" min="0" value="0" class="${field}" /></label><label class="grid gap-1.5"><span>Thinking</span><select name="thinking" class="${field}"><option value="none">Not sent (default)</option><option value="disabled">Disabled</option><option value="enabled">Enabled</option></select></label><label class="grid gap-1.5"><span>Reasoning effort</span><select name="effort" class="${field}"><option value="none">Not sent (default)</option><option>low</option><option>medium</option><option>high</option><option>xhigh</option></select></label></div><p data-status class="mt-3 hidden text-sm"></p><footer class="mt-5 flex justify-end gap-2 border-t border-border pt-4"><button type="button" data-test class="rounded-md border border-border px-3 py-2 text-sm">Test connection</button><button type="button" data-cancel class="rounded-md border border-border px-3 py-2 text-sm">취소</button><button type="submit" class="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground">저장</button></footer></form></section>`;
    document.body.appendChild(el); modal = el;
    const form = el.querySelector("[data-form]"), status = el.querySelector("[data-status]"), values = () => Object.fromEntries(new FormData(form).entries());
    const show = (message, error = false) => { status.textContent = message; status.className = `mt-3 text-sm ${error ? "text-destructive" : "text-muted-foreground"}`; };
    const saved = el.querySelector("[data-saved]");
    const loadSaved = async () => {
      saved.textContent = "등록된 모델을 불러오는 중…";
      try {
        const [profilesResponse, currentResponse] = await Promise.all([
          fetch("/api/llm-providers", { credentials: "include" }),
          fetch("/api/product/provider", { credentials: "include" }),
        ]);
        if (!profilesResponse.ok || !currentResponse.ok) throw new Error("등록된 모델을 불러오지 못했습니다.");
        const profiles = await profilesResponse.json();
        const current = await currentResponse.json();
        saved.replaceChildren();
        if (!Array.isArray(profiles) || profiles.length === 0) {
          saved.textContent = "등록된 모델이 없습니다.";
          return;
        }
        for (const profile of profiles) {
          const row = document.createElement("div");
          row.className = "flex items-center justify-between gap-3 rounded-md border border-border px-3 py-2";
          const info = document.createElement("div");
          info.className = "min-w-0";
          const name = document.createElement("div");
          name.className = "truncate font-medium text-foreground";
          name.textContent = profile.model;
          const provider = document.createElement("div");
          provider.className = "text-xs text-muted-foreground";
          provider.textContent = (providers.find(([id]) => id === profile.provider) || [null, profile.provider])[1];
          info.append(name, provider);
          const button = document.createElement("button");
          button.type = "button";
          button.className = "shrink-0 rounded-md border border-border px-2.5 py-1.5 text-xs hover:bg-accent disabled:cursor-not-allowed disabled:opacity-50";
          const active = current.model === profile.model && current.provider === profile.provider;
          button.textContent = active ? "사용 중" : "삭제";
          button.disabled = active;
          button.setAttribute("aria-label", String(profile.model) + " 삭제");
          if (active) button.title = "사용 중인 모델은 다른 모델을 활성화한 뒤 삭제할 수 있습니다.";
          button.onclick = async () => {
            if (!window.confirm('"' + profile.model + '" 모델과 저장된 API 키를 삭제할까요?')) return;
            button.disabled = true;
            try {
              const response = await fetch("/api/llm-providers/" + encodeURIComponent(profile.id), {
                method: "DELETE", credentials: "include",
              });
              if (!response.ok) throw new Error("모델을 삭제하지 못했습니다. HTTP " + response.status);
              try { localStorage.removeItem("tempera-model-profile:" + profile.model); } catch {}
              close();
              window.location.reload();
            } catch (error) {
              button.disabled = false;
              show(error.message || "모델을 삭제하지 못했습니다.", true);
            }
          };
          row.append(info, button);
          saved.append(row);
        }
      } catch (error) {
        saved.textContent = error.message || "등록된 모델을 불러오지 못했습니다.";
      }
    };
    void loadSaved();
    el.querySelector("[data-close]").onclick = close; el.querySelector("[data-cancel]").onclick = close;
    el.querySelector("[name=format]").onchange = (event) => { const base = el.querySelector("[name=base_url]"); if (!base.value && event.target.value === "ollama") base.value = "http://127.0.0.1:11434/v1"; };
    el.querySelector("[data-test]").onclick = async () => { const v = values(); if (!v.base_url) return show("Base URL을 입력하세요.", true); show("Testing connection…"); try { const response = await fetch(`${String(v.base_url).replace(/\/$/, "")}/models`, { headers: v.api_key ? { Authorization: `Bearer ${v.api_key}` } : {}, signal: AbortSignal.timeout(10000) }); if (!response.ok) throw new Error(`HTTP ${response.status}`); show("Connection successful."); } catch (error) { show(`Connection failed: ${error.message || "request failed"}`, true); } };
    form.onsubmit = async (event) => { event.preventDefault(); const v = values(); if (!v.model?.trim()) return show("모델 이름을 입력하세요.", true); if (v.format !== "ollama" && !v.api_key?.trim()) return show("API 키를 입력하세요.", true); show("저장 중…"); try { const response = await fetch("/api/llm-providers", { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ provider: v.format, model: v.model.trim(), base_url: v.base_url?.trim() || null, api_key: v.api_key?.trim() || "local" }) }); if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(response.status === 409 ? "이미 등록된 모델입니다." : body.detail || `HTTP ${response.status}`); } localStorage.setItem(`tempera-model-profile:${v.model.trim()}`, JSON.stringify(v)); close(); window.location.reload(); } catch (error) { show(error.message || "저장하지 못했습니다.", true); } };
  };
  const apply = () => { const button = [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "모델 추가" && !b.dataset.modelProfileBound && !b.closest("[data-llm-page]")); if (!button) return; button.dataset.modelProfileBound = "true"; button.addEventListener("click", (event) => { event.preventDefault(); event.stopImmediatePropagation(); open(); }, true); };
  new MutationObserver(apply).observe(document.documentElement, { childList: true, subtree: true }); apply();
})();
