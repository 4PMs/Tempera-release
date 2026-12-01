// Select the ROE-RS protection level once per Run. The backend remains authoritative:
// this control only adds the selected value to the existing Run request.
(() => {
  "use strict";
  const KEY = "tempera-roe-rs-masking-mode";
  const APPROVAL_KEY = "tempera-roe-rs-benchmark-approved";
  const MODES = [
    ["full", "Full Protection", "Rules plus the configured local model (default)."],
    ["fast", "Fast Mode", "Rules only; unknown sensitive prose is not classified by the model."],
    ["benchmark", "Benchmark Mode", "Synthetic isolated data only; explicit approval required."],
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
    if (location.pathname !== "/start" || document.getElementById("tempera-roe-rs-mode")) return;
    const host = document.querySelector("main") || document.body;
    const panel = document.createElement("section");
    panel.id = "tempera-roe-rs-mode";
    panel.style.cssText = "margin:0 0 12px;padding:12px 16px;border:1px solid var(--border);border-radius:10px;background:var(--card);color:var(--foreground)";
    panel.innerHTML = `<div style="font-size:13px;font-weight:600;margin-bottom:8px">ROE-RS Masking Mode</div>
      <select aria-label="ROE-RS Masking Mode" style="height:32px;min-width:230px;padding:0 8px;border:1px solid var(--input);border-radius:6px;background:var(--background);color:var(--foreground);font:inherit">
        ${MODES.map(([value, label]) => `<option value="${value}">${label}</option>`).join("")}
      </select>
      <span data-mode-help style="display:block;margin-top:6px;font-size:12px;color:var(--muted-foreground)"></span>
      <label data-benchmark-approval style="display:none;margin-top:8px;font-size:12px"><input type="checkbox" /> I confirm synthetic isolated benchmark data and operator approval.</label>`;
    const select = panel.querySelector("select");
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
