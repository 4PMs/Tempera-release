// Select the ROE-RS protection level once per Run. The backend remains authoritative:
// this control only adds the selected value to the existing Run request.
(() => {
  "use strict";
  const KEY = "tempera-roe-rs-masking-mode";
  const APPROVAL_KEY = "tempera-roe-rs-benchmark-approved";
  const MODES = [
    ["full", "Full Protection", "규칙과 설정된 로컬 모델로 민감 정보를 가립니다(기본)"],
    ["fast", "Fast Mode", "규칙만 사용합니다. 규칙으로 알 수 없는 민감한 서술은 모델이 분류하지 않습니다"],
    ["benchmark", "Benchmark Mode", "격리된 합성 데이터에만 사용합니다. 명시적인 승인이 필요합니다"],
  ];
  const read = (key, fallback) => { try { return localStorage.getItem(key) || fallback; } catch { return fallback; } };
  const write = (key, value) => { try { localStorage.setItem(key, value); } catch {} };
  const selected = () => read(KEY, "full");

  const originalFetch = window.fetch;
  if (!window.__temperaRoeRsMaskingFetch) {
    window.__temperaRoeRsMaskingFetch = true;
    window.fetch = async (input, init = {}) => {
      const url = String(input instanceof Request ? input.url : input);
      if (!/\/api\/runs\/(batch|draft)$/.test(url) || !init.body) return originalFetch(input, init);
      let body;
      try { body = JSON.parse(init.body); } catch { return originalFetch(input, init); }
      const mode = selected();
      body.roe_rs_masking_mode = mode;
      if (mode === "benchmark") {
        body.run_profile = "benchmark";
        body.roe_rs_benchmark_approved = read(APPROVAL_KEY, "false") === "true";
      } else {
        body.roe_rs_benchmark_approved = false;
      }
      return originalFetch(input, { ...init, body: JSON.stringify(body) });
    };
  }

  const mount = () => {
    if (location.pathname !== "/start") return;
    // Wait for the page's own <main>: falling back to <body> put this panel above the app header, behind the sidebar.
    const host = document.querySelector("main");
    if (!host) return;
    const existing = document.getElementById("tempera-roe-rs-mode");
    if (existing) { if (existing.parentElement !== host) host.prepend(existing); return; }
    const panel = document.createElement("section");
    panel.id = "tempera-roe-rs-mode";
    panel.style.cssText = "margin:0 0 12px;padding:12px 16px;border:1px solid var(--border);border-radius:10px;background:var(--card);color:var(--foreground);display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px 24px;align-items:start";
    panel.innerHTML = `<div data-cell><div style="font-size:13px;font-weight:500;margin-bottom:8px">ROE-RS Masking Mode</div>
      <select aria-label="ROE-RS Masking Mode" style="height:32px;min-width:230px;padding:0 8px;border:1px solid var(--input);border-radius:6px;background:var(--background);color:var(--foreground);font:inherit">
        ${MODES.map(([value, label]) => `<option value="${value}">${label}</option>`).join("")}
      </select>
      <span data-mode-help style="display:block;margin-top:6px;font-size:12px;color:var(--muted-foreground)"></span>
      <label data-benchmark-approval style="display:none;margin-top:8px;font-size:12px"><input type="checkbox" /> 격리된 합성 벤치마크 데이터이며 운영자가 승인했음을 확인합니다</label></div>`;
    const select = panel.querySelector("select");
    // the page's own input look (30px, rounded-lg), not the browser default
    select.removeAttribute("style");
    select.className = "h-[30px] w-full rounded-lg border border-border bg-card px-3 text-sm text-foreground shadow-none outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50";
    const help = panel.querySelector("[data-mode-help]");
    const approval = panel.querySelector("[data-benchmark-approval]");
    const checkbox = approval.querySelector("input");
    const refresh = () => {
      const mode = select.value;
      write(KEY, mode);
      help.textContent = MODES.find(([value]) => value === mode)?.[2] || "";
      approval.style.display = mode === "benchmark" ? "block" : "none";
      if (mode !== "benchmark") checkbox.checked = false;
      write(APPROVAL_KEY, String(checkbox.checked));
    };
    select.value = selected();
    checkbox.checked = read(APPROVAL_KEY, "false") === "true";
    select.addEventListener("change", refresh);
    checkbox.addEventListener("change", refresh);
    refresh();
    host.prepend(panel);
  };
  new MutationObserver(mount).observe(document.body, { childList: true, subtree: true });
  mount();
})();
