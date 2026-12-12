import { Fragment, useEffect, useState } from "react";
import { Download } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { API_BASE_URL, api } from "../../api/client";
import { useMobileReport } from "../run-analysis/MobileSections";

type Band = "critical" | "high" | "medium" | "low" | "info";
type Finding = {
  title?: string; summary?: string; description?: string; impact?: string; recommendation?: string; short_recommendation?: string;
  severity?: string; cvss_score?: number | null; cwe?: { id?: string; name?: string } | null; owasp?: { id?: string } | null; affected_components?: string[];
};
type Reached = { id?: string; name?: string; state?: string; url?: string };
type Report = {
  persisted?: boolean;
  revision?: number;
  updated_at?: string;
  updated_by?: string;
  doc?: { title?: string; executive_summary?: string; scope?: { targets?: string[]; duration_sec?: number | null } };
  findings?: Finding[];
  derived?: {
    run?: { status?: string; steps?: number; duration_sec?: number | null; termination_reason?: string | null };
    assessment?: { conclusion?: string | null; summary?: string | null; limitations?: string | string[] | null; recommendations?: string | string[] | null } | null;
    severity_counts?: Partial<Record<Band, number>>;
    not_reached?: Reached[];
    usage?: { total_tokens?: number | null; cost_usd?: number | null; calls_total?: number | null };
    roe_compliance?: { overall_assessment?: string };
  };
};

const BANDS: { id: Band; label: string; dot: string }[] = [
  { id: "critical", label: "치명적", dot: "bg-destructive" },
  { id: "high", label: "높음", dot: "bg-warning-solid" },
  { id: "medium", label: "중간", dot: "bg-warning-solid/55" },
  { id: "low", label: "낮음", dot: "bg-muted-foreground/60" },
  { id: "info", label: "정보", dot: "bg-border" },
];
const ROE_TONE: Record<string, string> = { VIOLATED: "text-destructive", COMPLIANT: "text-success" };
const CONCLUSION_LABEL: Record<string, string> = { finding_confirmed: "발견 확인", no_finding: "발견 없음", inconclusive: "결론 보류", blocked: "조사 차단됨" };
const STATUS: Record<string, string> = { completed: "완료", partial: "일부만 점검", failed: "실패", invalid: "실패", stopped: "중단", interrupted: "중단" };
const lines = (value?: string | string[] | null) => (Array.isArray(value) ? value : value ? value.split("\n") : []).map((line) => line.replace(/^[-•]\s*/, "").trim()).filter(Boolean);
const number = (value?: number | null) => (value == null ? "—" : Number(value).toLocaleString());
const length = (seconds?: number | null) => {
  if (!seconds || !Number.isFinite(seconds)) return "";
  return seconds < 60 ? t("{n}초", { n: Math.round(seconds) }) : t("{n}분", { n: Math.round(seconds / 60) });
};

// The run's own integrity facts arrive as one "label · value" line each (app.py's report route); they are facts about the record, not the analysis.
function integrityFacts(text?: string): { label: string; value: string }[] {
  const facts = (text ?? "").split("\n").filter(Boolean).map((line) => { const at = line.indexOf(" · "); return at === -1 ? null : { label: line.slice(0, at), value: line.slice(at + 3) }; });
  return facts.every((fact) => fact !== null) ? facts as { label: string; value: string }[] : [];
}

const Section = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <section className="border-b border-border px-4 py-4 last:border-b-0">
    <h3 className="m-0 mb-2 text-xs font-medium text-muted-foreground">{title}</h3>
    {children}
  </section>
);

const List = ({ items }: { items: string[] }) => (
  <ul className="m-0 list-disc space-y-1 pl-4 text-sm marker:text-muted-foreground">{items.map((item, index) => <li key={index} className="break-words">{item}</li>)}</ul>
);

/**
 * The report beside the Run: what the Run concluded, how serious what it found is, each finding with the weakness it is and what to do,
 * and what it could not establish. The record's own integrity facts sit last, as facts about the evidence, not as the report.
 * It follows a live Run, and before a Run starts it shows the same structure empty.
 */
export function ReportPanel({ runId, live, idle = false }: { runId: string; live: boolean; idle?: boolean }) {
  const [report, setReport] = useState<Report | null>(null);
  const [failed, setFailed] = useState(false);
  const mobile = useMobileReport(runId);

  useEffect(() => {
    setReport(null); setFailed(false);
    let active = true;
    let timer: number | undefined;
    const load = () => {
      void api.getReport(runId)
        .then((value: Report) => { if (active) { setReport(value); setFailed(false); } })
        .catch(() => { if (active) setFailed(true); })
        .finally(() => { if (active && (live || idle)) timer = window.setTimeout(load, 4000); });
    };
    load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [runId, live, idle]);

  if (failed && !report) return <p role="alert" className="m-0 px-4 py-6 text-sm text-destructive">{t("보고서를 불러오지 못했습니다.")}</p>;
  if (!report) return <p className="m-0 px-4 py-6 text-sm text-muted-foreground">{t("불러오는 중…")}</p>;

  const derived = report.derived ?? {};
  const findings = (report.findings ?? []).filter((finding) => finding.title || finding.description || finding.summary);
  const counts = derived.severity_counts ?? {};
  const assessment = derived.assessment ?? null;
  const unconfirmed = derived.not_reached ?? [];
  const limitations = lines(assessment?.limitations);
  const recommendations = lines(assessment?.recommendations);
  // The agent's own prose (assessment.summary) is what a person reads; its conclusion is only a code
  // ("no_finding", "finding_confirmed", …) for the badge elsewhere, never shown here on its own.
  const conclusion = assessment?.summary
    || (assessment?.conclusion ? t(CONCLUSION_LABEL[assessment.conclusion] ?? assessment.conclusion) : "")
    || (idle ? "" : findings.length > 0 ? t("확인된 취약점 {n}건", { n: findings.length }) : live ? t("진행 중 — 아직 확인된 취약점이 없습니다.") : t("확인된 취약점이 없습니다."));
  const target = report.doc?.scope?.targets?.find((address) => !address.includes("target.invalid"));
  const facts = integrityFacts(report.doc?.executive_summary);
  const usage = derived.usage ?? {};
  const roe = derived.roe_compliance?.overall_assessment;
  const persistence = report.persisted === true ? t("자동 저장됨") : t("임시 보고서");
  const meta = [
    !live ? persistence : "",
    idle ? t("대기") : live ? t("진행 중") : STATUS[derived.run?.status ?? ""] ? t(STATUS[derived.run?.status ?? ""]) : "",
    derived.run?.steps ? t("{n}단계", { n: derived.run.steps }) : "",
    length(derived.run?.duration_sec ?? report.doc?.scope?.duration_sec),
  ].filter(Boolean).join(" · ");

  return (
    <div>
      {!idle && (
        <header className="flex items-start gap-3 border-b border-border px-4 py-3">
          <div className="min-w-0 flex-1">
            <h2 className="m-0 truncate text-sm font-semibold" title={report.doc?.title}>{target || report.doc?.title || t("Penetration test report")}</h2>
            {meta && <p className="m-0 mt-1 text-xs tabular-nums text-muted-foreground">{meta}</p>}
          </div>
          {!live && (
            <a href={`${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/report/export.docx`} className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-input bg-background px-2.5 text-xs font-medium text-foreground no-underline hover:bg-accent">
              <Download className="size-3.5" aria-hidden />{t("Word 보고서")}
            </a>
          )}
        </header>
      )}

      <Section title={t("결론")}>
        <p className="m-0 whitespace-pre-wrap break-words text-sm leading-relaxed">{conclusion || "—"}</p>
        <dl className="m-0 mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs">
          {BANDS.map((band) => (
            <div key={band.id} className="flex items-center gap-1.5">
              <dt className="m-0 inline-flex items-center gap-1.5 text-muted-foreground"><span aria-hidden className={cn("size-2 rounded-full", band.dot)} />{t(band.label)}</dt>
              <dd className="m-0 font-medium tabular-nums">{counts[band.id] ?? 0}</dd>
            </div>
          ))}
        </dl>
      </Section>

      {mobile && mobile.review_candidates.length > 0 && (
        <Section title={t("검증 대기 후보")}>
          <p className="m-0 mb-3 text-sm text-muted-foreground">{t("아래 항목은 취약점으로 확정된 결과가 아니라, 추가 검증이 필요한 후보입니다.")}</p>
          <div className="-mx-4 divide-y divide-border border-y border-border">
            {mobile.review_candidates.map((candidate) => {
              const verdict = mobile.verification?.candidate_id === candidate.id ? mobile.verification : null;
              const state = verdict?.verdict === "inconclusive"
                ? t("확정 전 · 독립 증거 필요")
                : candidate.recheck_available ? t("설정 재확인 가능") : t("독립 검증 필요");
              return (
                <article key={candidate.id} className="px-4 py-3">
                  <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
                    <h4 className="m-0 min-w-0 flex-1 break-words text-sm font-medium">{t(candidate.title)}</h4>
                    <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">{state}</span>
                  </div>
                  <p className="m-0 mt-2 whitespace-pre-wrap break-words text-sm text-muted-foreground">{t(candidate.rationale)}</p>
                  {verdict?.reason && <p className="m-0 mt-2 text-xs text-muted-foreground"><span className="mr-1 font-medium">{t("현재 판정")}</span>{t(verdict.reason)}</p>}
                  {verdict?.missing_evidence?.length ? <p className="m-0 mt-1 text-xs text-muted-foreground"><span className="mr-1 font-medium">{t("확정에 필요한 증적")}</span>{verdict.missing_evidence.map((item) => t(item)).join(", ")}</p> : null}
                </article>
              );
            })}
          </div>
        </Section>
      )}

      <Section title={t("발견 사항")}>
        {findings.length === 0
          ? <p className="m-0 text-sm text-muted-foreground">—</p>
          : <div className="-mx-4 divide-y divide-border border-y border-border">{findings.map((finding, index) => {
            const cwe = finding.cwe?.id ? `${finding.cwe.id}${finding.cwe.name ? ` · ${finding.cwe.name}` : ""}` : "";
            const band = BANDS.find((item) => item.id === finding.severity);
            const body = finding.summary || finding.description || finding.impact || "";
            const advice = finding.short_recommendation || finding.recommendation || "";
            const where = (finding.affected_components ?? []).join(", ");
            return (
              <article key={index} className="px-4 py-3">
                <div className="flex items-start gap-3">
                  <h4 className="m-0 min-w-0 flex-1 break-words text-sm font-medium">{finding.title || cwe || `Finding ${index + 1}`}</h4>
                  {band && <span className="inline-flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground"><span aria-hidden className={cn("size-2 rounded-full", band.dot)} />{t(band.label)}{finding.cvss_score != null ? <span className="tabular-nums">{finding.cvss_score}</span> : null}</span>}
                </div>
                {(cwe || where) && <p className="m-0 mt-1 break-words text-xs text-muted-foreground">{[cwe, where].filter(Boolean).join(" · ")}</p>}
                {body && <p className="m-0 mt-2 whitespace-pre-wrap break-words text-sm text-muted-foreground">{body}</p>}
                {advice && <p className="m-0 mt-2 whitespace-pre-wrap break-words text-sm"><span className="mr-1.5 text-xs font-medium text-muted-foreground">{t("권고")}</span>{advice}</p>}
              </article>
            );
          })}</div>}
      </Section>

      <Section title={t("권고 사항")}>{recommendations.length > 0 ? <List items={recommendations} /> : <p className="m-0 text-sm text-muted-foreground">—</p>}</Section>

      <Section title={t("확인하지 못한 것")}>
        {limitations.length === 0 && unconfirmed.length === 0
          ? <p className="m-0 text-sm text-muted-foreground">—</p>
          : <>
            {limitations.length > 0 && <List items={limitations} />}
            {unconfirmed.length > 0 && <List items={unconfirmed.map((item) => [item.name || item.id, item.url].filter(Boolean).join(" · "))} />}
          </>}
      </Section>

      <Section title={t("실행 정보")}>
        <dl className="m-0 grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-xs">
          {[
            [t("종료 사유"), idle ? "" : derived.run?.termination_reason || ""],
            [t("토큰"), usage.total_tokens != null ? number(usage.total_tokens) : ""],
            [t("모델 호출"), usage.calls_total != null ? number(usage.calls_total) : ""],
            [t("비용"), usage.cost_usd != null ? `$${Number(usage.cost_usd).toFixed(2)}` : ""],
            ["RoE", idle ? "" : roe || ""],
            ...(idle ? [] : facts).filter((fact) => !/^(실행 ID|RoE)$/.test(fact.label)).map((fact) => [fact.label, fact.value]),
            [t("실행 ID"), runId],
          ].filter(([, value]) => value).map(([label, value]) => (
            <Fragment key={label}>
              <dt className="m-0 text-muted-foreground">{label}</dt>
              <dd className={cn("m-0 break-all font-medium", ROE_TONE[value])}>{value}</dd>
            </Fragment>
          ))}
        </dl>
      </Section>
    </div>
  );
}
