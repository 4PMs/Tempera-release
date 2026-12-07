import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { api } from "../../api/client";

type Finding = { title?: string; description?: string; impact?: string; short_recommendation?: string; severity?: string | number; cvss_score?: string | number; cwe?: { id?: string; name?: string } };
type Report = { status?: string; doc?: { title?: string; executive_summary?: string }; findings?: Finding[] };

// The backend falls back to one pre-formatted "실행 ID · …\nRoE · …" string (app.py's run report route) before a real
// report doc exists. Parsed into label/value facts here so it reads as status, not as a summary paragraph.
const ROE_TONE: Record<string, string> = { VIOLATED: "text-destructive", COMPLIANT: "text-success" };

function SummaryFacts({ text }: { text: string }) {
  const lines = text.split("\n").filter(Boolean);
  const facts = lines.map((line) => { const sep = line.indexOf(" · "); return sep === -1 ? null : { label: line.slice(0, sep), value: line.slice(sep + 3) }; });
  if (facts.some((fact) => fact === null)) return <p className="mb-0 mt-1 whitespace-pre-wrap text-xs text-muted-foreground">{text}</p>;
  return (
    <dl className="m-0 mt-2 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1 text-xs">
      {facts.map((fact, index) => (
        <>
          <dt key={`${index}-k`} className="m-0 text-muted-foreground">{fact!.label}</dt>
          <dd key={`${index}-v`} className={cn("m-0 truncate font-medium", ROE_TONE[fact!.value])}>{fact!.value}</dd>
        </>
      ))}
    </dl>
  );
}

/** The report as it stands, beside the Run: the summary and each finding with the weakness it is. It follows a live Run. */
export function ReportPanel({ runId, live }: { runId: string; live: boolean }) {
  const [report, setReport] = useState<Report | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setReport(null); setFailed(false);
    let active = true;
    let timer: number | undefined;
    const load = () => {
      void api.getReport(runId)
        .then((value: Report) => { if (active) { setReport(value); setFailed(false); } })
        .catch(() => { if (active) setFailed(true); })
        .finally(() => { if (active && live) timer = window.setTimeout(load, 4000); });
    };
    load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [runId, live]);

  if (failed && !report) return <p role="alert" className="m-0 px-4 py-6 text-sm text-destructive">{t("보고서를 불러오지 못했습니다.")}</p>;
  if (!report) return <p className="m-0 px-4 py-6 text-sm text-muted-foreground">{t("불러오는 중…")}</p>;
  const findings = report.findings ?? [];
  return (
    <div>
      <div className="border-b border-border bg-muted/30 px-4 py-4">
        <h2 className="m-0 text-sm font-semibold">{report.doc?.title || t("Penetration test report")}</h2>
        {report.doc?.executive_summary
          ? <SummaryFacts text={report.doc.executive_summary} />
          : report.status && <p className="mb-0 mt-1 whitespace-pre-wrap text-xs text-muted-foreground">{report.status}</p>}
      </div>
      {findings.length === 0
        ? <p className="m-0 px-4 py-6 text-center text-sm text-muted-foreground">{live ? t("실행 중 — 아직 확인된 취약점이 없습니다.") : t("확인된 취약점이 없습니다.")}</p>
        : findings.map((finding, index) => {
          const cwe = finding.cwe?.id ? `${finding.cwe.id}${finding.cwe.name ? ` · ${finding.cwe.name}` : ""}` : "";
          const body = finding.description || finding.impact || finding.short_recommendation || "";
          return (
            <article key={index} className="border-b border-border px-4 py-3 last:border-b-0">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <h3 className="m-0 break-words text-sm font-medium">{finding.title || cwe || `Finding ${index + 1}`}</h3>
                  {cwe && <p className="mb-0 mt-1 text-xs text-muted-foreground">{cwe}</p>}
                </div>
                <span className="shrink-0 rounded-md bg-secondary px-2 py-1 text-xs">{finding.severity || finding.cvss_score || "—"}</span>
              </div>
              {body && <p className="mb-0 mt-2 whitespace-pre-wrap break-words text-sm text-muted-foreground">{body}</p>}
            </article>
          );
        })}
    </div>
  );
}
