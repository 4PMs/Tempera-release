import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { api } from "../../api/client";

type Finding = { title?: string; description?: string; impact?: string; short_recommendation?: string; severity?: string | number; cvss_score?: string | number; cwe?: { id?: string; name?: string } };
type Report = { status?: string; doc?: { title?: string; executive_summary?: string }; findings?: Finding[] };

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
      <div className="border-b border-border px-4 py-3">
        <h2 className="m-0 text-sm font-semibold">{report.doc?.title || t("Penetration test report")}</h2>
        <p className="mb-0 mt-1 whitespace-pre-wrap text-xs text-muted-foreground">{report.doc?.executive_summary || report.status || ""}</p>
      </div>
      {findings.length === 0
        ? <p className="m-0 px-4 py-8 text-center text-sm text-muted-foreground">{t("확인된 취약점이 없습니다.")}</p>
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
