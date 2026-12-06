// "Independent verification" under a Run's findings: what the Agent reported next to what the Gateway's own record shows.
// Every value is a field of GET /api/runs/{id}/finding-verification, written in words; nothing is derived from severity and no state is
// invented. The Console's own "confirmed" (a review that accepted the Agent's report) is a different thing and stays where it is.
(() => {
  "use strict";
  const ROUTE = /^\/analysis\/([^/]+)\/findings\/?$/;
  const POLL_MS = 5000;
  const ID = "tp-finding-verification";
  let runId = null, panel = null, timer = null, lastHtml = "", busy = false, last = 0;

  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const word = (table, value) => (value == null || value === "" ? "—" : (table[value] || String(value).replace(/_/g, " ")));

  const STATE = { verified: "독립 검증됨", refuted: "반박됨", inconclusive: "증적 부족", not_verified: "검증 안 됨" };
  const STATE_NOTE = {
    verified: "Gateway가 기록한 요청과 응답이 Agent의 주장과 맞습니다.",
    refuted: "Gateway나 저장된 응답이 Agent의 주장과 맞지 않습니다.",
    inconclusive: "판정할 증적이 부족합니다. 취약점이 없다는 뜻이 아닙니다.",
    not_verified: "검증 결과가 없거나 검증이 실패했습니다. 취약점이 아니라는 뜻이 아닙니다.",
  };
  const PROVENANCE = { independent_confirmed: "Gateway 독립 증적", agent_only: "Agent 기록뿐", unavailable: "증적 없음", mismatch: "Agent와 Gateway가 다름", unsupported: "지원하지 않음" };
  const INTEGRITY = { valid: "정상", missing: "없음", invalid: "손상됨", unavailable: "확인할 수 없음", unsupported: "지원하지 않음" };
  const CORRELATION = { matched: "Gateway 기록과 일치", mismatch: "Gateway 기록과 다름", missing: "대응하는 Gateway 기록 없음", unsupported: "지원하지 않음" };
  const REACHABILITY = { observed: "접근 확인됨", not_observed: "접근을 확인하지 못함", unknown: "알 수 없음", unsupported: "지원하지 않음" };
  const LEVEL = { none: "없음", traffic_backed: "트래픽 근거", corroborated: "교차 확인", safe_proof: "Safe Proof" };
  const IMPACT = { none: "없음", limited: "제한적", confirmed: "확인됨", unknown: "알 수 없음" };
  const OBSERVED = { observed: "관측됨", not_observed: "관측되지 않음", unknown: "알 수 없음", unsupported: "지원하지 않음" };
  const EXPLOIT = { confirmed: "확인됨", not_confirmed: "확인하지 못함", unknown: "알 수 없음", unsupported: "지원하지 않음" };
  const ROE = { compliant: "준수", violated: "위반", unknown: "알 수 없음", unsupported: "지원하지 않음" };
  const SEVERITY = { critical: "치명", high: "높음", medium: "중간", low: "낮음" };
  const CORRELATION_RUN = { matched: "일치", partial: "일부 일치", mismatch: "불일치", unavailable: "확인할 수 없음" };

  // The verifier's own fixed sentences, in Korean. Any other sentence (a claim rule's detail, a model's note) is shown as the Agent wrote it.
  const REASON = {
    "finding has no evidence references": "Finding에 증적 참조가 없습니다.",
    "task_id is unavailable for evidence correlation": "증적을 Gateway 기록과 대조할 task_id가 없습니다.",
    "contradicted: the Gateway's observation does not agree with the Agent's capture": "모순: Gateway가 관측한 내용이 Agent가 기록한 내용과 다릅니다.",
    "independent Gateway provenance and endpoint correlation are unavailable": "Gateway 독립 출처와 엔드포인트 대조를 확인할 수 없습니다.",
    "contradicted: evidence endpoint does not match the Finding endpoint": "모순: 증적의 엔드포인트가 Finding의 엔드포인트와 다릅니다.",
    "finding has no ClaimSpec": "Finding에 검증할 주장(ClaimSpec)이 없습니다.",
    "no trusted VerificationRule applies to ClaimSpec": "이 주장에 적용할 수 있는 검증 규칙이 없습니다.",
    "VerificationRule claim type mismatch": "검증 규칙과 주장 유형이 맞지 않습니다.",
    "claim is supported but trusted independent correlation is incomplete": "주장은 뒷받침되지만 독립 대조가 완전하지 않습니다.",
  };
  const reasonText = (text) => {
    if (REASON[text]) return REASON[text];
    let m = /^evidence (\S+) could not be read: (.*)$/.exec(text);
    if (m) return `증적 ${m[1].slice(0, 12)}…을 읽을 수 없습니다: ${m[2]}`;
    m = /^semantic stage unavailable: (.*)$/.exec(text);
    if (m) return `의미 검증 단계를 쓸 수 없습니다: ${m[1]}`;
    return text;
  };

  // What the verdict did NOT establish, said from its own fields (no new states).
  const limits = (v) => {
    if (!v) return ["검증 결과가 없어 어떤 것도 확인되지 않았습니다."];
    const out = [];
    if (v.evidence_provenance !== "independent_confirmed") out.push("Gateway의 독립 증적으로 확인하지 못했습니다.");
    if (v.exploitability !== "confirmed") out.push("악용 가능성은 확인하지 않았습니다.");
    if (v.observed_test_impact !== "observed" || v.impact === "none" || v.impact === "unknown") out.push("시험에서 영향이 관측되지 않았습니다.");
    if (v.reachability !== "observed") out.push("대상에 닿았는지 확인하지 못했습니다.");
    return out;
  };

  const dot = (state) => `<span aria-hidden="true" style="display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;border:1.5px solid var(--foreground);background:${state === "verified" ? "var(--foreground)" : "transparent"}"></span>`;
  const cellStyle = "padding:8px 12px 4px;vertical-align:top;border-top:1px solid var(--border)";
  const headStyle = "padding:6px 12px;text-align:left;font-size:12px;font-weight:500;color:var(--muted-foreground)";

  const detail = (v) => {
    const rows = [
      ["증적 무결성", word(INTEGRITY, v.evidence_integrity)], ["증적 출처", word(PROVENANCE, v.evidence_provenance)],
      ["Gateway 대조", word(CORRELATION, v.evidence_correlation)], ["도달성", word(REACHABILITY, v.reachability)],
      ["검증 수준", word(LEVEL, v.verification_level)], ["Safe Proof 적용", v.verification_level === "safe_proof" ? "적용됨" : "적용되지 않음"],
      ["시험 영향", word(OBSERVED, v.observed_test_impact)], ["확인된 영향", word(IMPACT, v.impact)],
      ["악용 가능성", word(EXPLOIT, v.exploitability)], ["RoE 준수", word(ROE, v.roe_compliance)],
      ["판정 규칙", v.rule_id ? `${v.rule_id}${v.rule_version ? ` v${v.rule_version}` : ""}` : "—"],
    ];
    return `<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:6px 20px;margin-top:8px">${rows.map(([k, val]) => `<div><div style="font-size:12px;color:var(--muted-foreground)">${k}</div><div>${esc(val)}</div></div>`).join("")}</div>`;
  };

  const claimText = (claim) => (claim && typeof claim === "object" ? Object.entries(claim).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(", ") : "");

  const row = (unique, observations) => {
    const obs = (unique.observation_indexes || []).map((i) => observations[i]).filter(Boolean);
    const shown = obs.find((o) => o.verification_state === unique.verification_state) || obs[0] || {};
    const v = shown.verdict || null;
    const reasons = [...new Set(obs.flatMap((o) => o.verdict?.reasons || []))];
    const err = obs.map((o) => o.error).filter(Boolean)[0];
    const state = unique.verification_state;
    const cwe = (unique.cwe_ids || []).join(", ");
    return `<tr>
      <td style="${cellStyle}"><div style="font-weight:500">${esc(unique.name)}</div>
        <div style="font-size:12px;color:var(--muted-foreground)">Agent 보고 · 심각도 ${esc(word(SEVERITY, unique.severity))}${cwe ? ` · ${esc(cwe)}` : ""}${unique.observation_count > 1 ? ` · 관측 ${unique.observation_count}회` : ""}</div>
        ${unique.claim ? `<div style="font-size:12px;color:var(--muted-foreground)">주장: ${esc(claimText(unique.claim))}</div>` : ""}</td>
      <td style="${cellStyle}">${dot(state)}${esc(word(STATE, state))}<div style="font-size:12px;color:var(--muted-foreground)">${esc(STATE_NOTE[state] || "")}</div></td>
      <td style="${cellStyle}">${esc(v ? word(PROVENANCE, v.evidence_provenance) : (shown.evidence_present ? "Agent 기록뿐" : "증적 없음"))}
        <div style="font-size:12px;color:var(--muted-foreground)">${v ? `무결성 ${esc(word(INTEGRITY, v.evidence_integrity))}` : `증적 참조 ${esc((unique.evidence_refs || []).length)}건`}</div></td>
      <td style="${cellStyle}">${reasons.length ? reasons.map((r) => `<div>${esc(reasonText(r))}</div>`).join("") : esc(err ? `검증 오류: ${err}` : "기록된 근거 없음")}</td>
    </tr>
    <tr><td colspan="4" style="padding:0 12px 8px"><details data-key="d-${esc(unique.key)}"><summary style="cursor:pointer;font-size:12px;color:var(--muted-foreground)">검증 상세와 한계</summary>
        ${v ? detail(v) : ""}
        <ul style="margin:8px 0 0;padding-left:18px;font-size:12px;color:var(--muted-foreground)">${limits(v).map((l) => `<li>${esc(l)}</li>`).join("")}</ul></details></td></tr>`;
  };

  const render = (data) => {
    const uniques = data.unique_findings || [];
    const observations = data.findings || [];
    const post = data.post_run;
    const gateway = post
      ? `Gateway 증적 ${post.independent_evidence ? "봉인 확인됨" : "봉인을 확인하지 못함"}${post.correlation?.declared_action_count != null ? ` · Agent가 선언한 요청 ${post.correlation.declared_action_count}건 중 ${post.correlation.matched_count ?? 0}건이 Gateway 기록과 일치` : ""}`
      : "Run 종료 후 Gateway 대조 결과 없음";
    const counts = data.counts?.by_state || {};
    const summary = uniques.length ? Object.keys(STATE).filter((s) => counts[s]).map((s) => `${STATE[s]} ${counts[s]}`).join(" · ") : "";
    const body = uniques.length
      ? `<table style="width:100%;border-collapse:collapse;font-size:13px"><thead><tr><th style="${headStyle}">발견 (Agent 보고)</th><th style="${headStyle}">검증 상태</th><th style="${headStyle}">증적</th><th style="${headStyle}">판정 근거</th></tr></thead><tbody>${uniques.map((u) => row(u, observations)).join("")}</tbody></table>`
      : `<p style="margin:0;padding:12px;font-size:13px;color:var(--muted-foreground)">${data.mode ? "검증 결과에 기록된 Finding이 없습니다." : "이 Run에서는 Finding 검증이 실행되지 않았습니다."} 위 발견은 Agent의 보고이며 독립 증적으로 확인된 것이 아닙니다.</p>`;
    return `<div style="padding:12px 16px 4px"><h3 class="m-0 text-sm font-medium">독립 검증</h3>
      <p style="margin:4px 0 0;font-size:12px;color:var(--muted-foreground)">${esc(gateway)}${summary ? ` · ${esc(summary)}` : ""}</p>
      <p style="margin:2px 0 0;font-size:12px;color:var(--muted-foreground)">위의 "확정"은 Agent의 보고를 검토에서 수락했다는 뜻이고, 이 표의 독립 검증과는 별개입니다. 검증 결과는 참고용이며 확정을 대신하지 않습니다.</p></div>${body}`;
  };

  const place = (markup) => {
    const scroller = document.querySelector('section[aria-label="Run 분석"] > div.overflow-y-auto');
    if (!scroller) return;
    if (!panel?.isConnected) {
      panel = document.createElement("section");
      panel.id = ID;
      panel.className = "rounded-lg border border-border bg-card";
      // the page's own cards sit 24px in from both sides
      panel.style.cssText = "max-width:1392px;margin:16px 24px 24px";
      scroller.appendChild(panel);
      lastHtml = "";
    }
    if (markup === lastHtml) return;
    const open = new Set([...panel.querySelectorAll("details[open]")].map((d) => d.dataset.key));
    panel.innerHTML = markup;
    panel.querySelectorAll("details").forEach((d) => { if (open.has(d.dataset.key)) d.open = true; });
    lastHtml = markup;
  };

  const failure = (message) => `<div style="padding:12px 16px"><h3 class="m-0 text-sm font-medium">독립 검증</h3><p style="margin:6px 0 0;font-size:13px;color:var(--muted-foreground)">${esc(message)}</p></div>`;

  const load = async () => {
    if (busy) return;
    busy = true;
    last = Date.now();
    try { await run(); } finally { busy = false; }
  };
  const run = async () => {
    window.clearTimeout(timer);
    const match = ROUTE.exec(location.pathname);
    if (!match) { panel?.remove(); panel = null; runId = null; lastHtml = ""; return; }
    runId = decodeURIComponent(match[1]);
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/finding-verification`, { cache: "no-store" });
      if (response.ok) place(render(await response.json()));
      else place(failure(`검증 결과를 불러오지 못했습니다 (${response.status}). 이 Run의 발견은 독립 증적으로 확인되지 않은 상태로 보세요.`));
    } catch {
      place(failure("검증 결과를 불러오지 못했습니다. 이 Run의 발견은 독립 증적으로 확인되지 않은 상태로 보세요."));
    }
    timer = window.setTimeout(load, POLL_MS);
  };

  new MutationObserver(() => {
    const match = ROUTE.exec(location.pathname);
    if (match && (decodeURIComponent(match[1]) !== runId || !panel?.isConnected) && Date.now() - last > 1000) load();
    if (!match && panel) { panel.remove(); panel = null; runId = null; lastHtml = ""; window.clearTimeout(timer); }
  }).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("popstate", load);
  load();
})();
