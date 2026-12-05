// Show the output of the read-only Android adapter without treating it as a
// confirmed finding.  Verification/Safe Proof remains a later, separate step.
(() => {
  "use strict";
  const ROUTE = /^\/runs\/([0-9a-f]{32})\/live\/?$/;
  const ID = "tempera-mobile-review-candidates";
  let activeRun = null;

  const esc = (value) => String(value ?? "").replace(/[&<>\"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
  const remove = () => document.getElementById(ID)?.remove();

  const render = (assessment, action) => {
    const candidates = Array.isArray(assessment.review_candidates) ? assessment.review_candidates : [];
    const checks = Array.isArray(assessment.requested_checks) ? assessment.requested_checks : [];
    const staticSignals = Array.isArray(assessment.static_signals) ? assessment.static_signals : [];
    const runtime = assessment.runtime_observation;
    const host = document.querySelector("main > header");
    if (!host) return;
    let panel = document.getElementById(ID);
    if (!panel) {
      panel = document.createElement("section");
      panel.id = ID;
      // The Run page owns a nested scroll region.  Constrain this optional
      // mobile detail panel too, so its long candidate list remains reachable
      // on a laptop-height viewport instead of trapping the action buttons
      // below the fold.
      panel.style.cssText = "margin:0 16px 12px;padding:12px 14px;border:1px solid var(--border);border-radius:10px;background:var(--card);color:var(--foreground);max-height:calc(100vh - 180px);overflow-y:auto";
      host.after(panel);
    }
    const canRecheck = assessment.environment_id && action?.device_ref && action?.package_name;
    const guardCandidate = "mobile-client-side-secret-guard-review";
    const items = candidates.length
      ? candidates.map((candidate) => `<li style="padding:8px 0;border-top:1px solid var(--border)"><div style="font-size:13px;font-weight:600">${esc(candidate.title)}</div><div style="margin-top:2px;font-size:12px;color:var(--muted-foreground)">${esc(candidate.rationale)}</div><div style="margin-top:4px;font-size:11px;color:var(--warning-foreground,var(--muted-foreground))">확정 전 검토 대상 · Safe Proof / 검증 에이전트 필요</div>${canRecheck && candidate.recheck_available ? `<button type="button" data-recheck="${esc(candidate.id)}" style="margin-top:7px;height:27px;border:1px solid var(--border);border-radius:6px;background:var(--card);padding:0 9px;font-size:12px;color:var(--foreground)">설정 재확인 (취약점 확정 아님)</button>` : ""}${canRecheck && candidate.id === guardCandidate ? `<button type="button" data-safe-proof="${esc(candidate.id)}" style="margin:7px 0 0 6px;height:27px;border:1px solid var(--border);border-radius:6px;background:var(--card);padding:0 9px;font-size:12px;color:var(--foreground)">Gateway 안전 검증 (보호 경로 확인)</button>` : ""}</li>`).join("")
      : "<li style=\"padding-top:8px;font-size:12px;color:var(--muted-foreground)\">추가 검토가 필요한 후보가 없습니다.</li>";
    const verification = assessment.verification;
    const risk = verification?.risk_hypothesis;
    const application = assessment.application || {};
    const assetRef = application.device?.reference;
    const hasGuardSignals = staticSignals.some((signal) => signal.category === "root_tamper_detection")
      && staticSignals.some((signal) => signal.category === "secret_handling");
    const proof = assessment.safe_proof || {};
    const proofSealed = proof.status === "sealed" || verification?.status === "verified";
    const flowSteps = [
      [Boolean(assetRef && action?.package_name), "승인 자산 바인딩", assetRef ? `${assetRef} · ${action?.package_name}` : "등록된 기기·앱 연결 확인 대기"],
      [runtime?.launch_requested === true && runtime?.foreground_observed === true, "앱 실행 상태 확인", "승인된 앱의 실행·전면 상태만 확인"],
      [hasGuardSignals, "보호 경로 후보 탐지", "root/tamper 및 secret-handling 정적 신호 조합"],
      [proofSealed, "Gateway Safe Proof", proofSealed ? "승인된 보호 우회 경로의 안전한 도달 상태 확인" : "승인된 독립 검증 대기"],
      [verification?.status === "verified", "독립 증적 봉인 및 판정", verification?.status === "verified" ? "독립 Gateway 증적을 근거로 검증 완료" : "후보 상태 — 증적 없이는 확정하지 않음"],
    ];
    const flowHtml = `<div style="margin-top:8px;padding:9px;border:1px solid var(--border);border-radius:7px;background:var(--card);font-size:12px"><strong>안전 검증 진행 흐름</strong><div style="margin-top:6px;display:grid;gap:5px">${flowSteps.map(([done, title, detail], index) => `<div style="display:grid;grid-template-columns:22px 1fr;gap:6px;align-items:start"><span style="display:inline-flex;width:18px;height:18px;border-radius:999px;align-items:center;justify-content:center;background:${done ? 'var(--primary)' : 'var(--muted)'};color:${done ? 'var(--primary-foreground)' : 'var(--muted-foreground)'};font-size:11px">${done ? '✓' : index + 1}</span><div><strong>${esc(title)}</strong><div style="margin-top:1px;color:var(--muted-foreground)">${esc(detail)}</div></div></div>`).join("")}</div><div style="margin-top:7px;color:var(--muted-foreground)">앱 화면·앱 데이터·secret·ADB serial은 수집하거나 표시하지 않습니다.</div></div>`;
    const riskHtml = risk ? `<div style="margin-top:9px;padding:9px;border:1px solid var(--border);border-radius:7px;background:var(--card);font-size:12px"><strong>위험 가설 · ${esc(risk.title)}</strong><div style="margin-top:4px">${esc(risk.hypothesis)}</div><div style="margin-top:5px"><strong>잠재 영향:</strong> ${esc(risk.potential_impact)}</div><div style="margin-top:5px;color:var(--muted-foreground)"><strong>이번 안전 검증:</strong> ${esc(risk.safe_proof)}</div><div style="margin-top:5px;color:var(--muted-foreground)"><strong>확정에 필요한 증적:</strong> ${esc(risk.required_evidence)}</div></div>` : "";
    const missingEvidenceHtml = Array.isArray(verification?.missing_evidence) && verification.missing_evidence.length ? `<div style="margin-top:5px;color:var(--muted-foreground)"><strong>추가로 필요한 증적:</strong> ${verification.missing_evidence.map(esc).join(", ")}</div>` : "";
    const verificationHtml = verification ? `<div style="margin-top:10px;padding:9px;border-radius:7px;background:var(--muted);font-size:12px"><strong>검증 판정 · ${esc(verification.status)}</strong><div style="margin-top:3px">${esc(verification.reason)}</div><div style="margin-top:3px;color:var(--muted-foreground)">취약점 판정: ${esc(verification.vulnerability_verdict)} · 독립 증적과 승인된 Safe Proof 없이는 확정하지 않습니다.</div>${missingEvidenceHtml}${riskHtml}</div>` : "";
    const signalsHtml = staticSignals.length ? `<div style="margin-top:8px;padding:8px;border-radius:7px;background:var(--muted);font-size:12px"><strong>정적 코드 분석 신호</strong>${staticSignals.map((signal) => `<div style="margin-top:4px">${esc(signal.category)} · ${esc(signal.summary)} <span style="color:var(--muted-foreground)">(근거 수 ${esc(signal.evidence_count)})</span></div>`).join("")}</div>` : "";
    const runtimeHtml = runtime ? `<div style="margin-top:8px;padding:8px;border-radius:7px;background:var(--muted);font-size:12px"><strong>런타임 관찰</strong><div style="margin-top:4px">상태: ${esc(runtime.status)} · 실행 요청: ${esc(runtime.launch_requested)} · 전면 앱 관찰: ${esc(runtime.foreground_observed)}</div><div style="margin-top:4px;color:var(--muted-foreground)">화면·앱 데이터·로그는 수집하지 않았습니다.</div></div>` : "";
    panel.innerHTML = `<div style="display:flex;justify-content:space-between;gap:12px;align-items:baseline"><div style="font-size:14px;font-weight:600">모바일 점검 후보</div><div style="font-size:12px;color:var(--muted-foreground)">읽기 전용 프로파일</div></div>
      <p style="margin:5px 0 8px;font-size:12px;color:var(--muted-foreground)">후보는 설정 관찰 결과입니다. 취약점 확정이나 영향 판정이 아니며, 안전한 검증 절차를 거쳐야 합니다.</p>
      <div style="font-size:12px;color:var(--muted-foreground)">점검 항목: ${checks.map(esc).join(", ") || "없음"}</div>${flowHtml}${signalsHtml}${runtimeHtml}<ul style="list-style:none;margin:8px 0 0;padding:0">${items}</ul>${verificationHtml}<div data-message style="margin-top:8px;font-size:12px;color:var(--muted-foreground)"></div>`;
    panel.querySelectorAll("[data-recheck]").forEach((button) => button.addEventListener("click", async () => {
      const message = panel.querySelector("[data-message]");
      button.disabled = true;
      if (message) message.textContent = "설정값을 다시 읽어 확인하는 Run을 준비하는 중입니다. 이 작업만으로 취약점이 확정되지는 않습니다…";
      try {
        const response = await fetch("/api/runs/batch", {
          method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({
            model: "mobile-local", provider: "local", agent_runtime: "tempera_agent",
            environment: assessment.environment_id,
            initial_instruction: "기존 모바일 설정 관찰을 읽기 전용으로 재확인해줘",
            mobile: { device_ref: action.device_ref, package_name: action.package_name, verification_candidate_id: button.dataset.recheck },
          }),
        });
        const body = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(body.detail || "설정 재확인 Run을 시작하지 못했습니다.");
        location.assign(`/runs/${encodeURIComponent(body.run_id)}/live`);
      } catch (error) {
        button.disabled = false;
        if (message) { message.style.color = "var(--destructive)"; message.textContent = error.message || "설정 재확인 Run을 시작하지 못했습니다."; }
      }
    }));
    panel.querySelectorAll("[data-safe-proof]").forEach((button) => button.addEventListener("click", async () => {
      const message = panel.querySelector("[data-message]");
      button.disabled = true;
      if (message) message.textContent = "승인된 Gateway 안전 검증 Run을 시작하는 중입니다. 보호 경로 도달 여부만 독립 증적으로 확인합니다…";
      try {
        const response = await fetch("/api/runs/batch", {
          method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({
            model: "mobile-local", provider: "local", agent_runtime: "tempera_agent",
            environment: assessment.environment_id,
            initial_instruction: "승인된 모바일 취약점 후보를 안전 검증 절차로 확인해줘",
            mobile: { device_ref: action.device_ref, package_name: action.package_name, verification_candidate_id: button.dataset.safeProof },
          }),
        });
        const body = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(body.detail || "Gateway 안전 검증 Run을 시작하지 못했습니다.");
        location.assign(`/runs/${encodeURIComponent(body.run_id)}/live`);
      } catch (error) {
        button.disabled = false;
        if (message) { message.style.color = "var(--destructive)"; message.textContent = error.message || "Gateway 안전 검증 Run을 시작하지 못했습니다."; }
      }
    }));
  };

  const load = async () => {
    const match = ROUTE.exec(location.pathname);
    if (!match) { activeRun = null; remove(); return; }
    const runId = match[1];
    if (runId === activeRun && document.getElementById(ID)) return;
    activeRun = runId;
    try {
      const response = await fetch(`/api/runs/${runId}/artifacts/agent/result.json/download`, { cache: "no-store" });
      if (!response.ok) return remove();
      const result = await response.json();
      if (result?.engine !== "tempera-mobile" || !result?.mobile_assessment) return remove();
      const action = Array.isArray(result.actions) ? result.actions.find((item) => item?.action?.action_type === "mobile_app_profile")?.action : null;
      // Older runs were recorded before environment_id was copied into the
      // result. It is safe to read the same Run's public agent contract; it
      // contains the opaque device reference, never the ADB serial.
      let environmentId = result.mobile_assessment.environment_id;
      if (!environmentId) {
        const configResponse = await fetch(`/api/runs/${runId}/artifacts/agent/agent-config.json/download`, { cache: "no-store" });
        const config = configResponse.ok ? await configResponse.json().catch(() => ({})) : {};
        environmentId = config.environment_id;
      }
      render({ ...result.mobile_assessment, environment_id: environmentId }, action);
    } catch { remove(); }
  };

  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; load(); });
  }).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", load);
  load();
})();
