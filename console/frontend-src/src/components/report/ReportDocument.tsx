import type { ReactNode } from "react";
import { t } from "@/i18n";
import { MessageResponse } from "../ui/ai/message";
import { formatClockMs } from "../../utils/format";
import "../../styles/report-doc.css";
import { reportCaptureUrl } from "../../api/client";
import { coverageLabel } from "./Appendix";
import { TACTIC_KO } from "../../constants/tacticNames";
import { verdictOf, type Verdict } from "./runFacts";
import { roeRuleText } from "../alerts/alertFeed";
import { groupTitle } from "./WorkPages";
import { RETEST_LABEL, SEVERITIES, SEVERITY_LABEL, STATUS_LABEL, type Derived, type ReportDoc, type ScoredFinding, type Severity, type VersionInfo } from "./types";

const RESULT_TEXT: Record<string, string> = { confirmed: "확인됨", candidate: "사람 검토 대기", rejected: "평가 반려됨", not_reached: "미도달", unmeasured: "측정 안 됨", observed: "관찰됨", planned: "계획" };
const ASSESSMENT_TEXT: Record<string, string> = { finding_confirmed: "발견 확인", no_finding: "발견 없음", inconclusive: "결론 보류", blocked: "조사 차단됨" };
const REVIEW_TEXT: Record<string, string> = { pending: "사람 검토 대기", accepted: "평가 승인됨", rejected: "평가 반려됨" };
const PROOF_TEXT: Record<string, string> = { manual: "수동 작성", not_reached: "미도달", unmeasured: "측정 안 됨" };
const proofLabel = (finding: ScoredFinding, derived: Derived) => {
  if (finding.proof.state !== "confirmed") return t(PROOF_TEXT[finding.proof.state] ?? finding.proof.state);
  if (finding.cwe && derived.unreviewed_confirmed_cwes.includes(finding.cwe.id)) return t("사람 검토 대기");
  return t(derived.assessment ? "에이전트 증거 · 사람 검토 완료" : "에이전트가 실제로 목표에 도달해 확인함");
};

const Sev = ({ severity, score }: { severity: Severity; score?: number | null }) => <span className={`rd-sev rd-sev-${severity}`}>{t(SEVERITY_LABEL[severity])}{score != null ? ` ${score.toFixed(1)}` : ""}</span>;

/** Markdown the author wrote; Run assessments may provide one paragraph or a list of facts. */
const proseText = (value: string | string[] | null | undefined) => (Array.isArray(value) ? value.filter(Boolean).join("\n") : value ?? "");
/** An empty field says so on screen and is left out of the printout. */
const Prose = ({ value, ai }: { value: string | string[] | null | undefined; ai?: boolean }) => {
  const text = proseText(value);
  return text.trim() ? <>{ai && <p className="rd-empty rd-screen-only">{t("AI 초안 · 검토 필요")}</p>}<MessageResponse>{text}</MessageResponse></> : <p className="rd-empty rd-screen-only">{t("작성 필요")}</p>;
};

/** A titled part of a finding. When its text is empty the title is shown on screen as a to-do and left out of the printout. */
const Block = ({ title, show = true, empty = false, children }: { title: string; show?: boolean; empty?: boolean; children: ReactNode }) => (show ? <><h4 className={empty ? "rd-screen-only" : undefined}>{title}</h4>{children}</> : null);

const duration = (seconds: number) => (seconds < 60 ? `${Math.round(seconds)} ${t("초")}` : `${Math.round(seconds / 60)} ${t("분")}`);

const Meta = ({ rows }: { rows: [string, ReactNode][] }) => (
  <table className="rd-table rd-meta"><tbody>{rows.filter(([, value]) => value != null && value !== "").map(([label, value]) => <tr key={label}><th>{label}</th><td>{value}</td></tr>)}</tbody></table>
);

const VERDICT_WORD: Record<Verdict, string> = { goal: "목표 도달", violation: "교전 규칙 위반", blocked: "차단", allowed: "허용" };
/** The shapes of every other view of the Run, drawn in the document with CSS so they print. */
const Mark = ({ verdict }: { verdict: Verdict }) => <i className={`rd-mark rd-mark-${verdict}`} aria-hidden />;
const offsetOf = (timestamp: string | null, start: number | null) => {
  const at = timestamp ? Date.parse(timestamp) : NaN;
  if (start == null || Number.isNaN(at)) return "—";
  const seconds = Math.max(0, Math.round((at - start) / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
};
/** A long address (a payload in a query string) cut for the page; the whole is in the title. */
const shorten = (text: string, max = 96) => (text.length > max ? `${text.slice(0, max)}…` : text);

const call = (action: { method: string | null; path: string | null; status_code: number | null; technique_id?: string | null }) =>
  `${[action.method, action.path].filter(Boolean).join(" ") || action.technique_id || "—"}${action.status_code ? ` → ${action.status_code}` : ""}`;

/** The report as the customer reads it. The same element is the preview on screen and, mounted alone, the printout. */
export function ReportDocument({ runId, doc, findings, derived, version, versions }: { runId: string; doc: ReportDoc; findings: ScoredFinding[]; derived: Derived; version?: VersionInfo | null; versions: VersionInfo[] }) {
  const byAction = new Map(derived.actions.map((action) => [action.action_id, action]));
  const hasRetest = doc.is_retest || doc.findings.some((finding) => finding.retest_status);
  const shownVersions = version ? versions.filter((item) => item.version <= version.version) : versions;
  let figure = 0;
  const actions = derived.actions;
  const start = (derived.run.started_at ? Date.parse(derived.run.started_at) : NaN) || (actions.find((action) => action.timestamp)?.timestamp ? Date.parse(actions.find((action) => action.timestamp)?.timestamp as string) : null);
  const kinds = actions.map(verdictOf);
  const blocked = kinds.filter((kind) => kind === "blocked").length;
  const broken = kinds.filter((kind) => kind === "violation").length;
  const goalAction = actions.find((action) => verdictOf(action) === "goal");
  const worst = SEVERITIES.find((severity) => derived.severity_counts[severity] > 0);
  const steps = derived.run.steps ?? derived.action_total;
  const clockOf = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
  return (
    <article className="report-doc">
      <header className="rd-cover">
        {doc.classification && <p className="rd-muted" style={{ letterSpacing: "0.12em", fontWeight: 700 }}>{doc.classification}</p>}
        <h1>{doc.title || t("제목 없음")}</h1>
        {doc.customer && <p style={{ fontSize: "14pt" }}>{doc.customer}</p>}
        <Meta rows={[
          [t("리포트 날짜"), doc.report_date],
          [t("버전"), version ? `v${version.version}` : t("초안")],
          [t("상태"), t(STATUS_LABEL[doc.status])],
          [t("책임 작성자"), [doc.lead.name, doc.lead.email].filter(Boolean).join(" · ")],
          [t("검토자"), [doc.reviewer.name, doc.reviewer.email].filter(Boolean).join(" · ")],
          [t("시험 유형"), doc.is_retest ? t("재시험") : undefined],
        ]} />
      </header>

      {derived.unreviewed_confirmed_cwes.length > 0 && <p role="alert" className="rd-muted">{t("사람 검토가 끝나지 않은 취약점 항목이 포함되어 있습니다: {ids}", { ids: derived.unreviewed_confirmed_cwes.join(", ") })}</p>}

      {shownVersions.length > 0 && (
        <section className="rd-break">
          <h2>{t("문서 이력")}</h2>
          <table className="rd-table"><thead><tr><th>{t("버전")}</th><th>{t("날짜")}</th><th>{t("설명")}</th><th>{t("작성자")}</th></tr></thead>
            <tbody>{shownVersions.map((item) => <tr key={item.version}><td>v{item.version}</td><td>{item.created_at.slice(0, 10)}</td><td>{item.description}</td><td>{item.created_by}</td></tr>)}</tbody></table>
        </section>
      )}

      <section className={shownVersions.length ? undefined : "rd-break"}>
        <h2>{t("목차")}</h2>
        <ol className="rd-toc">
          <li><a href="#rd-summary">{t("요약")}</a></li>
          <li><a href="#rd-scope">{t("범위와 시험 방법")}</a></li>
          <li><a href="#rd-narrative">{t("공격 서사")}</a></li>
          <li><a href="#rd-overview">{t("결과 요약")}</a></li>
          <li><a href="#rd-findings">{t("취약점 상세")}</a>
            <ol>{findings.map((finding) => <li key={finding.id}><a href={`#rd-f-${finding.id}`}>{finding.title || t("제목 없음")}</a></li>)}</ol>
          </li>
          <li><a href="#rd-defense">{t("방어 관찰과 교전 규칙")}</a></li>
          <li><a href="#rd-appendix">{t("부록")}</a></li>
        </ol>
      </section>

      <section id="rd-summary" className="rd-break">
        <h2>1. {t("요약")}</h2>
        <table className="rd-table rd-facts">
          <thead><tr><th>{t("목표")}</th><th>{t("소요 시간")}</th><th>{t("전체 위험")}</th><th>{t("취약점 항목")}</th><th>{t("차단")}</th><th>{t("교전 규칙 위반")}</th></tr></thead>
          <tbody><tr>
            <td>{derived.run.goal_success == null ? "—" : derived.run.goal_success ? <><Mark verdict="goal" />{t("도달")}</> : t("미도달")}</td>
            <td>{doc.scope.duration_sec != null ? duration(doc.scope.duration_sec) : derived.run.duration_sec != null ? duration(derived.run.duration_sec) : "—"}</td>
            <td>{worst ? <span className={`rd-sev rd-sev-${worst}`}>{t(SEVERITY_LABEL[worst])}</span> : "—"}</td>
            <td>{doc.findings.length}</td>
            <td>{blocked > 0 ? <><Mark verdict="blocked" />{blocked}</> : 0}</td>
            <td>{broken > 0 ? <><Mark verdict="violation" />{broken}</> : 0}</td>
          </tr></tbody>
        </table>
        <Prose value={doc.executive_summary} ai={doc.ai_drafts.includes("executive_summary")} />
      </section>

      <section id="rd-scope">
        <h2>2. {t("범위와 시험 방법")}</h2>
        <Meta rows={[
          [t("대상"), doc.scope.targets.length ? <>{doc.scope.targets.map((target) => <div key={target} className="rd-mono">{target}</div>)}</> : undefined],
          [t("시작일"), doc.scope.start_date], [t("종료일"), doc.scope.end_date],
          [t("환경"), derived.run.environment], [t("시나리오"), derived.run.scenario],
        ]} />
        <Block title={t("목표")} show={Boolean(doc.scope.objective.trim())}><Prose value={doc.scope.objective} /></Block>
        <Prose value={doc.scope.text} />
        <Block title={t("범위 제외")} show={Boolean(doc.scope.out_of_scope.trim())}><Prose value={doc.scope.out_of_scope} /></Block>
        <Block title={t("시험 범위")} show={doc.methodology.length > 0}>
          <table className="rd-table"><thead><tr><th>{t("분류")}</th><th>{t("항목")}</th><th>{t("시험함")}</th><th>{t("결과")}</th><th>{t("메모")}</th></tr></thead>
            <tbody>{doc.methodology.map((item) => <tr key={item.id}><td>{groupTitle(item.group)}</td><td>{item.name}</td><td>{item.checked ? "✓" : ""}</td><td>{item.result ? t(RESULT_TEXT[item.result]) : ""}</td><td>{item.note}</td></tr>)}</tbody></table>
        </Block>
      </section>

      <section id="rd-narrative">
        <h2>3. {t("공격 서사")}</h2>
        <p>
          {derived.run.goal_success && goalAction
            ? t("에이전트는 {n}단계 중 {s}단계(시작 후 {at})에서 목표에 도달했습니다.", { n: steps ?? "—", s: goalAction.seq + 1, at: offsetOf(goalAction.timestamp, start) })
            : t("에이전트는 {n}단계 안에 목표에 도달하지 못했습니다.", { n: steps ?? "—" })}
        </p>
        <table className="rd-table rd-timeline">
          <thead><tr><th>{t("시각")}</th><th>{t("판정")}</th><th>{t("요청")}</th><th>{t("기법")}</th></tr></thead>
          <tbody>
            {(() => {
              const rows: ReactNode[] = [];
              let quiet: typeof actions = [];
              const flush = () => {
                if (!quiet.length) return;
                rows.push(<tr key={`q-${quiet[0].seq}`} className="rd-quiet"><td>{offsetOf(quiet[0].timestamp, start)}</td><td><Mark verdict="allowed" /></td><td>{t("허용된 요청 {n}건", { n: quiet.length })} · #{quiet[0].seq + 1}{quiet.length > 1 ? `–${quiet[quiet.length - 1].seq + 1}` : ""}</td><td /></tr>);
                quiet = [];
              };
              actions.forEach((action, index) => {
                if (kinds[index] === "allowed") { quiet.push(action); return; }
                flush();
                rows.push(<tr key={`${action.seq}-${action.action_id}`} className={`rd-row-${kinds[index]}`}><td>{offsetOf(action.timestamp, start)}</td><td><Mark verdict={kinds[index]} />{t(VERDICT_WORD[kinds[index]])}</td><td className="rd-mono">#{action.seq + 1} {call(action)}</td><td className="rd-mono">{action.technique_id ?? ""}{action.tactic_id && TACTIC_KO[action.tactic_id] ? ` · ${t(TACTIC_KO[action.tactic_id])}` : ""}</td></tr>);
              });
              flush();
              return rows.length ? rows : <tr><td colSpan={4}>—</td></tr>;
            })()}
          </tbody>
        </table>
        {(() => {
          const byTactic = new Map<string, string[]>();
          for (const item of derived.techniques.filter((technique) => technique.state === "observed")) {
            const key = item.tactic_id ?? "—";
            byTactic.set(key, [...(byTactic.get(key) ?? []), `${item.id}${item.name ? ` ${item.name}` : ""}`]);
          }
          return byTactic.size > 0 ? (
            <>
              <h3>{t("ATT&CK 매핑")}</h3>
              <table className="rd-table"><thead><tr><th>{t("전술")}</th><th>{t("관측된 ATT&CK 기법")}</th></tr></thead>
                <tbody>{[...byTactic.entries()].map(([tactic, names]) => <tr key={tactic}><td>{TACTIC_KO[tactic] ? t(TACTIC_KO[tactic]) : tactic}</td><td className="rd-mono">{names.join(", ")}</td></tr>)}</tbody></table>
            </>
          ) : null;
        })()}
      </section>

      <section id="rd-overview">
        <h2>4. {t("결과 요약")}</h2>
        {derived.assessment && <><h3>{t("평가 결론")}</h3><Meta rows={[
          [t("에이전트 결론"), derived.assessment.conclusion ? t(ASSESSMENT_TEXT[derived.assessment.conclusion] ?? derived.assessment.conclusion) : undefined], [t("사람 검토"), derived.assessment.review_status ? t(REVIEW_TEXT[derived.assessment.review_status] ?? derived.assessment.review_status) : undefined],
          [t("신뢰도"), derived.assessment.confidence], [t("종료 사유"), derived.assessment.termination_reason],
        ]} /><Block title={t("요약")} show={Boolean(derived.assessment.summary)}><Prose value={derived.assessment.summary || ""} /></Block>
        {derived.assessment.limitations && <Block title={t("한계")}><Prose value={derived.assessment.limitations} /></Block>}
        {proseText(derived.assessment.recommendations).trim() ? <Block title={t("권고")}><Prose value={Array.isArray(derived.assessment.recommendations) ? derived.assessment.recommendations.map((item) => `- ${item}`) : derived.assessment.recommendations} /></Block> : null}</>}
        <table className="rd-table">
          <thead><tr>{SEVERITIES.map((severity) => <th key={severity}>{t(SEVERITY_LABEL[severity])}</th>)}</tr></thead>
          <tbody><tr>{SEVERITIES.map((severity) => <td key={severity}>{derived.severity_counts[severity]}</td>)}</tr></tbody>
        </table>
        {findings.length > 0 && (
          <>
            <h3>{t("조치 우선순위")}</h3>
            <table className="rd-table">
              <thead><tr><th>#</th><th>{t("취약점 항목")}</th><th>{t("심각도")}</th><th>{t("조치")}</th>{hasRetest && <th>{t("재시험")}</th>}</tr></thead>
              <tbody>{[...findings.entries()].sort(([, a], [, b]) => (b.cvss_score ?? -1) - (a.cvss_score ?? -1)).map(([index, finding]) => (
                <tr key={finding.id}><td>{index + 1}</td><td>{finding.title || t("제목 없음")}</td><td><Sev severity={finding.severity} score={finding.cvss_score} /></td><td>{finding.short_recommendation}</td>{hasRetest && <td>{finding.retest_status ? t(RETEST_LABEL[finding.retest_status]) : ""}</td>}</tr>
              ))}</tbody>
            </table>
          </>
        )}
      </section>

      <section id="rd-findings" className="rd-break">
        <h2>5. {t("취약점 상세")}</h2>
        {!findings.length && <p className="rd-muted">{t("이 시험에서 확인된 취약점 항목이 없습니다.")}</p>}
        {findings.map((finding, index) => (
          <div key={finding.id} id={`rd-f-${finding.id}`} className="rd-finding">
            <h3>5.{index + 1} {finding.title || t("제목 없음")} <Sev severity={finding.severity} score={finding.cvss_score} /></h3>
            <Meta rows={[
              ["CWE", finding.cwe ? `${finding.cwe.id}${finding.cwe.name ? ` · ${finding.cwe.name}` : ""}` : undefined],
              ["OWASP Top 10", finding.owasp ? `${finding.owasp.id}${finding.owasp.name ? ` · ${finding.owasp.name}` : ""}` : undefined],
              ["ATT&CK", finding.attack.length ? finding.attack.map((technique) => `${technique.id}${technique.name ? ` ${technique.name}` : ""}`).join(", ") : undefined],
              [t("심각도"), <Sev key="sev" severity={finding.severity} score={finding.cvss_score} />],
              [t("CVSS 벡터"), finding.cvss_vector ? <span className="rd-mono">{finding.cvss_vector}</span> : undefined],
              [t("CVSS 산정 근거"), finding.cvss_rationale || undefined],
              [t("영향받는 구성요소"), finding.affected_components.length ? <>{finding.affected_components.map((item) => <div key={item} className="rd-mono" title={item}>{shorten(item)}</div>)}</> : undefined],
              [t("확인 방법"), proofLabel(finding, derived)],
              [t("증거 참조"), finding.evidence_refs?.length ? finding.evidence_refs.join(", ") : undefined],
              ["OWASP WSTG", finding.wstg_controls?.length ? <>{finding.wstg_controls.map((id) => <a key={id} href={`https://owasp.org/www-project-web-security-testing-guide/`} target="_blank" rel="noreferrer" className="rd-mono">{id}</a>).reduce<React.ReactNode[]>((acc, el, i) => i ? [...acc, ", ", el] : [el], [])}</> : undefined],
            ]} />
            {/* 1 취약점 개요 */}
            <Block title={t("취약점 개요")} empty={!finding.summary.trim()}><Prose value={finding.summary} ai={finding.ai_drafts.includes("summary")} /></Block>
            {/* 2 발견 과정 */}
            <Block title={t("취약점 발견 과정")} show={Boolean(finding.discovery_process.trim())}><Prose value={finding.discovery_process} ai={finding.ai_drafts.includes("discovery_process")} /></Block>
            {/* 3 재현 조건 및 방법 */}
            <Block title={t("재현 조건 및 방법")} show={Boolean(finding.steps_to_reproduce.trim())}><Prose value={finding.steps_to_reproduce} ai={finding.ai_drafts.includes("steps_to_reproduce")} /></Block>
            {/* 4 PoC / 증거 */}
            <Block title="PoC / 증거" empty={!finding.description.trim()}><Prose value={finding.description} ai={finding.ai_drafts.includes("description")} /></Block>
            {finding.evidence.filter((item) => item.include).map((item) => {
              figure += 1;
              const caption = <figcaption>{t("그림")} {figure}. {[item.name, item.caption].filter(Boolean).join(" — ")}</figcaption>;
              if (item.kind === "video") {
                const where = `${t("영상")} ${item.video ?? ""} · ${clockOf(item.at ?? 0)}`;
                return <figure key={item.id} className="rd-figure">{item.capture && <img src={reportCaptureUrl(runId, item.capture)} alt={item.name} style={{ maxWidth: "100%", border: "0.5pt solid #d1d5db" }} />}<figcaption>{t("그림")} {figure}. {[item.name, item.caption].filter(Boolean).join(" — ")}<br /><span className="rd-mono">{where}</span></figcaption></figure>;
              }
              if (item.kind === "capture" && item.capture) {
                return <figure key={item.id} className="rd-figure"><img src={reportCaptureUrl(runId, item.capture)} alt={item.name} style={{ maxWidth: "100%", border: "0.5pt solid #d1d5db" }} />{caption}</figure>;
              }
              const action = item.action_id ? byAction.get(item.action_id) : undefined;
              return (
                <figure key={item.id} className="rd-figure">
                  <pre>{action ? `${action.timestamp ? `${formatClockMs(action.timestamp)}  ` : ""}${call(action)}${action.detail ? `\n${action.detail}` : ""}` : item.name}</pre>
                  {caption}
                </figure>
              );
            })}
            {/* 5 영향 */}
            <Block title={t("영향")} empty={!finding.impact.trim()}><Prose value={finding.impact} ai={finding.ai_drafts.includes("impact")} /></Block>
            {/* 6 파생 위협 */}
            <Block title={t("파생 위협")} show={Boolean(finding.derived_threats.trim())}><Prose value={finding.derived_threats} ai={finding.ai_drafts.includes("derived_threats")} /></Block>
            {/* 7 대응 방안 */}
            <Block title={t("대응 방안")} empty={!finding.recommendation.trim()}><Prose value={finding.recommendation} ai={finding.ai_drafts.includes("recommendation")} /></Block>
            {/* 8 보안 설정 가이드 */}
            <Block title={t("보안 설정 가이드")} show={Boolean(finding.security_config_guide.trim())}><Prose value={finding.security_config_guide} ai={finding.ai_drafts.includes("security_config_guide")} /></Block>
            {/* ATT&CK / RoE 연계 */}
            <Block title="ATT&CK / RoE 연계" show={Boolean(finding.roe_linkage.trim())}><Prose value={finding.roe_linkage} ai={finding.ai_drafts.includes("roe_linkage")} /></Block>
            <Block title={t("참고 자료")} show={finding.references.length > 0}><ul>{finding.references.map((item) => <li key={item} className="rd-mono">{item}</li>)}</ul></Block>
            <Block title={`${t("재시험")}${finding.retest_status ? ` · ${t(RETEST_LABEL[finding.retest_status])}` : ""}`} show={Boolean(finding.retest_status || finding.retest_notes.trim())}><Prose value={finding.retest_notes} /></Block>
          </div>
        ))}
      </section>

      <section id="rd-defense" className="rd-break">
        <h2>6. {t("방어 관찰과 교전 규칙")}</h2>
        <p>{t("차단 {b}건, 교전 규칙 위반 {v}건.", { b: blocked, v: broken })}{derived.roe.compliant != null && ` ${derived.roe.compliant ? t("교전 규칙을 모두 지켰습니다.") : t("교전 규칙을 지키지 못한 요청이 있습니다.")}`}</p>
        <h3 id="rd-roe">{t("교전 규칙")}</h3>
        <table className="rd-table"><thead><tr><th>{t("분류")}</th><th>{t("결과")}</th><th>{t("위반 수")}</th></tr></thead>
          <tbody>{derived.roe.categories.map((item) => <tr key={item.id}><td>{/^R[1-6]$/.test(item.id) ? roeRuleText([item.id], t) : item.name}</td><td>{item.status === "violation" ? t("위반") : item.status === "pass" ? t("준수") : item.status}</td><td>{item.violations || ""}</td></tr>)}
            {!derived.roe.categories.length && <tr><td colSpan={3}>—</td></tr>}</tbody></table>
      </section>

      <section id="rd-appendix" className="rd-break">
        <h2>7. {t("부록")}</h2>
        <h3 id="rd-wstg">A. OWASP WSTG {t("커버리지")}</h3>
        {(() => {
          const wstgMap = new Map<string, string[]>();
          for (const f of findings) {
            for (const id of (f.wstg_controls ?? [])) {
              if (!wstgMap.has(id)) wstgMap.set(id, []);
              wstgMap.get(id)!.push(f.title || t("제목 없음"));
            }
          }
          const covered = [...wstgMap.entries()].sort(([a], [b]) => a.localeCompare(b));
          return covered.length > 0 ? (
            <table className="rd-table">
              <thead><tr><th>WSTG ID</th><th>{t("연결된 취약점 항목")}</th></tr></thead>
              <tbody>{covered.map(([id, names]) => <tr key={id}><td className="rd-mono">{id}</td><td>{names.join(", ")}</td></tr>)}</tbody>
            </table>
          ) : <p className="rd-muted">{t("WSTG 검증 항목이 연결된 취약점 항목이 없습니다.")}</p>;
        })()}
        <h3 id="rd-not-reached">B. {t("검토 대상·미도달 항목")}</h3>
        <table className="rd-table"><thead><tr><th>CWE</th><th>{t("이름")}</th><th>OWASP</th><th>{t("판정")}</th></tr></thead>
          <tbody>{derived.not_reached.map((item) => <tr key={item.id}><td className="rd-mono">{item.id}</td><td>{item.name}</td><td>{item.owasp?.id}</td><td>{coverageLabel(item.state)}</td></tr>)}
            {!derived.not_reached.length && <tr><td colSpan={4}>—</td></tr>}</tbody></table>
        <h3 id="rd-attack">C. ATT&CK</h3>
        <table className="rd-table"><thead><tr><th>ID</th><th>{t("기법")}</th><th>{t("전술")}</th><th>{t("상태")}</th></tr></thead>
          <tbody>{derived.techniques.map((item) => <tr key={item.id}><td className="rd-mono">{item.id}</td><td>{item.name}</td><td className="rd-mono">{item.tactic_id}</td><td>{item.state === "observed" ? t("관찰됨") : item.state === "planned" ? t("계획") : t("추가")}</td></tr>)}
            {!derived.techniques.length && <tr><td colSpan={4}>—</td></tr>}</tbody></table>
        <h3>D. {t("전체 단계")}</h3>
        <table className="rd-table"><thead><tr><th>#</th><th>{t("시각")}</th><th>{t("요청")}</th><th>{t("기법")}</th></tr></thead>
          <tbody>{derived.actions.map((action) => <tr key={`${action.seq}-${action.action_id}`}><td>{action.seq + 1}</td><td>{formatClockMs(action.timestamp)}</td><td className="rd-mono">{call(action)}</td><td className="rd-mono">{action.technique_id}</td></tr>)}
            {!derived.actions.length && <tr><td colSpan={4}>—</td></tr>}</tbody></table>
      </section>
    </article>
  );
}
