// Minimal Console entry point for the read-only Android adapter.  It uses the
// existing environment asset/link and Run APIs; only enrollment choices need a
// mobile-specific endpoint because the raw ADB serial must stay connector-local.
(() => {
  "use strict";
  const ID = "tempera-mobile-run";
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
  const request = async (url, init) => {
    const response = await fetch(url, { cache: "no-store", ...init, headers: { "content-type": "application/json", ...(init?.headers || {}) } });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "요청을 처리하지 못했습니다.");
    return body;
  };
  const key = (device, app) => `${device}|${app}`;
  const state = { environment: "", device: "", app: "", target: "", environments: [], enrollments: [], targets: [], livePreview: true };

  const allowed = () => new Set(state.enrollments.flatMap((row) => (row.approved_packages || []).map((app) => key(row.device_ref, app))));
  const packageOptions = () => (state.enrollments.find((row) => row.device_ref === state.device)?.approved_packages || []);
  const refreshTargets = async () => {
    if (!state.environment) { state.targets = []; return; }
    const [assets, links] = await Promise.all([
      request(`/api/environments/${encodeURIComponent(state.environment)}/assets`),
      request(`/api/environments/${encodeURIComponent(state.environment)}/asset-links`),
    ]);
    const byId = new Map((Array.isArray(assets) ? assets : []).map((row) => [row.id, row]));
    state.targets = (Array.isArray(links) ? links : []).flatMap((link) => {
      const left = byId.get(link.from_asset_id), right = byId.get(link.to_asset_id);
      const device = left?.asset_type === "mobile-device" ? left : right?.asset_type === "mobile-device" ? right : null;
      const app = left?.asset_type === "mobile-application" ? left : right?.asset_type === "mobile-application" ? right : null;
      if (!device?.address || !app?.address || !allowed().has(key(device.address, app.address))) return [];
      return [{ device: device.address, app: app.address, label: `${device.name} · ${app.name}` }];
    });
    if (!state.targets.some((row) => key(row.device, row.app) === state.target)) state.target = state.targets[0] ? key(state.targets[0].device, state.targets[0].app) : "";
  };
  const render = (panel) => {
    const apps = packageOptions();
    panel.innerHTML = `<div style="font-size:13px;font-weight:600">모바일 앱 점검</div>
      <p style="margin:5px 0 10px;font-size:12px;color:var(--muted-foreground)">로컬에 등록된 Android 기기와 승인 앱만 읽기 전용으로 확인합니다. ADB serial은 표시·저장하지 않습니다.</p>
      <div style="display:grid;gap:8px">
        <label style="font-size:12px">환경 <select data-field="environment" style="width:100%"><option value="">환경 선택</option>${state.environments.map((row) => `<option value="${esc(row.name)}"${row.name === state.environment ? " selected" : ""}>${esc(row.display_name || row.name)}</option>`).join("")}</select></label>
        <label style="font-size:12px">등록 기기 <select data-field="device" style="width:100%"><option value="">기기 선택</option>${state.enrollments.map((row) => `<option value="${esc(row.device_ref)}"${row.device_ref === state.device ? " selected" : ""}>${esc(row.device_ref)}</option>`).join("")}</select></label>
        <label style="font-size:12px">승인 앱 <select data-field="app" style="width:100%"><option value="">앱 선택</option>${apps.map((row) => `<option value="${esc(row)}"${row === state.app ? " selected" : ""}>${esc(row)}</option>`).join("")}</select></label>
        <button type="button" data-action="register" ${!state.environment || !state.device || !state.app ? "disabled" : ""}>모바일 자산 등록</button>
        <label style="font-size:12px">실행 대상 <select data-field="target" style="width:100%"><option value="">등록된 모바일 자산 선택</option>${state.targets.map((row) => `<option value="${esc(key(row.device, row.app))}"${key(row.device, row.app) === state.target ? " selected" : ""}>${esc(row.label)}</option>`).join("")}</select></label>
        <label style="font-size:12px">점검 요청 <textarea data-field="instruction" rows="2" style="width:100%">앱의 보안 설정을 점검해줘</textarea></label>
        <label style="font-size:12px;display:flex;gap:6px;align-items:center"><input data-field="livePreview" type="checkbox" ${state.livePreview ? "checked" : ""} /> 실시간 미리보기 <span style="color:var(--muted-foreground)">(승인된 에뮬레이터만 · 최신 화면 1장)</span></label>
        <button type="button" data-action="start" ${!state.target ? "disabled" : ""}>모바일 점검 시작</button>
        <div data-message style="font-size:12px;color:var(--muted-foreground)"></div>
      </div>`;
    panel.querySelectorAll("[data-field]").forEach((node) => node.addEventListener("change", async () => {
      state[node.dataset.field] = node.dataset.field === "livePreview" ? node.checked : node.value;
      if (node.dataset.field === "device") state.app = packageOptions()[0] || "";
      if (node.dataset.field === "environment") await refreshTargets();
      render(panel);
    }));
    const message = (text, error = false) => { const el = panel.querySelector("[data-message]"); el.style.color = error ? "var(--destructive)" : "var(--muted-foreground)"; el.textContent = text; };
    panel.querySelector("[data-action=register]").addEventListener("click", async () => {
      try {
        const [assets, links] = await Promise.all([request(`/api/environments/${encodeURIComponent(state.environment)}/assets`), request(`/api/environments/${encodeURIComponent(state.environment)}/asset-links`)]);
        let device = assets.find((row) => row.asset_type === "mobile-device" && row.address === state.device);
        if (!device) { device = { id: `mobile-device-${state.device.slice(-16)}`, name: `Android ${state.device.slice(-6)}`, asset_type: "mobile-device", address: state.device }; await request(`/api/environments/${encodeURIComponent(state.environment)}/assets`, { method: "POST", body: JSON.stringify(device) }); }
        let app = assets.find((row) => row.asset_type === "mobile-application" && row.address === state.app);
        if (!app) { app = { id: `mobile-app-${crypto.randomUUID().replaceAll("-", "")}`, name: state.app, asset_type: "mobile-application", address: state.app }; await request(`/api/environments/${encodeURIComponent(state.environment)}/assets`, { method: "POST", body: JSON.stringify(app) }); }
        if (!links.some((row) => (row.from_asset_id === device.id && row.to_asset_id === app.id) || (row.from_asset_id === app.id && row.to_asset_id === device.id))) await request(`/api/environments/${encodeURIComponent(state.environment)}/asset-links`, { method: "POST", body: JSON.stringify({ id: `mobile-link-${crypto.randomUUID().replaceAll("-", "")}`, from_asset_id: device.id, to_asset_id: app.id, label: "installed-on" }) });
        await refreshTargets(); render(panel); message("모바일 기기·앱을 환경 자산으로 등록했습니다.");
      } catch (error) { message(error.message || "모바일 자산 등록에 실패했습니다.", true); }
    });
    panel.querySelector("[data-action=start]").addEventListener("click", async () => {
      const [device_ref, package_name] = state.target.split("|");
      const instruction = panel.querySelector("[data-field=instruction]").value.trim();
      if (!device_ref || !package_name || !instruction) return message("대상과 점검 요청을 선택하세요.", true);
      const startButton = panel.querySelector("[data-action=start]");
      try {
        startButton.disabled = true;
        message("모바일 Run을 생성했습니다. 실행 화면으로 이동하는 중입니다…");
        const started = await request("/api/runs/batch", { method: "POST", body: JSON.stringify({ model: "mobile-local", provider: "local", agent_runtime: "tempera_agent", environment: state.environment, initial_instruction: instruction, mobile: { device_ref, package_name, live_preview: state.livePreview === true } }) });
        // Yield once so the acknowledgement renders before the heavier Run page mounts.
        // This prevents browsers from treating the immediate route transition as an
        // unresponsive submission and also makes duplicate clicks impossible.
        window.setTimeout(() => location.assign(`/runs/${encodeURIComponent(started.run_id)}/live`), 120);
      } catch (error) {
        startButton.disabled = false;
        message(error.message || "모바일 Run을 시작하지 못했습니다.", true);
      }
    });
  };
  const mount = async () => {
    if (location.pathname !== "/start") { document.getElementById(ID)?.remove(); return; }
    const anchor = document.getElementById("tempera-roe-rs-mode");
    if (!anchor || document.getElementById(ID)) return;
    const panel = document.createElement("div"); panel.id = ID; panel.style.cssText = "margin-top:12px;padding-top:12px;border-top:1px solid var(--border)"; anchor.append(panel);
    try {
      const [environments, mobile] = await Promise.all([request("/api/environments"), request("/api/mobile/enrollments")]);
      state.environments = Array.isArray(environments) ? environments : [];
      state.enrollments = Array.isArray(mobile.enrollments) ? mobile.enrollments : [];
      state.environment = state.environments[0]?.name || ""; state.device = state.enrollments[0]?.device_ref || ""; state.app = packageOptions()[0] || "";
      await refreshTargets(); render(panel);
    } catch { panel.textContent = "모바일 점검 설정을 불러오지 못했습니다."; }
  };
  let queued = false;
  new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; mount(); }); } }).observe(document.body, { childList: true, subtree: true });
  mount();
})();
