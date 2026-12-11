import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { recheckRequest, SEVERITIES, SEVERITY_LABEL, SEVERITY_TONE, shortDigest, type MobileReport, type MobileRow, type MobileSeverity } from "./mobileReport";

const SeverityBadge = ({ level }: { level: MobileSeverity }) => <Badge tone={SEVERITY_TONE[level]}>{t(SEVERITY_LABEL[level])}</Badge>;
const Fact = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="min-w-0"><div className="text-xs text-muted-foreground">{label}</div><div className="break-all text-sm">{children}</div></div>
);

function RowTable({ rows, empty }: { rows: MobileRow[]; empty: string }) {
  if (!rows.length) return <p className="m-0 px-4 py-3 text-sm text-muted-foreground">{empty}</p>;
  return (
    <table className="w-full border-collapse text-[13px]">
      <tbody>{rows.map((row) => (
        <tr key={row.id} className="border-t border-border first:border-t-0">
          <td className="w-20 px-4 py-2 align-top"><SeverityBadge level={row.severity} /></td>
          <td className="py-2 pr-4 align-top"><div className="font-medium">{t(row.title)}</div><div className="text-xs text-muted-foreground">{t(row.detail)}</div></td>
        </tr>
      ))}</tbody>
    </table>
  );
}

/** One mobile Run's profile laid out like a static-analysis report. Renders nothing for a Run that is not a mobile Run. */
export function MobileReportPanel({ runId, onOpenRun }: { runId: string; onOpenRun: (runId: string) => void }) {
  const [report, setReport] = useState<MobileReport | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setReport(null); setError("");
    let active = true;
    api.getRunMobile(runId).then((next) => { if (active) setReport(next); }).catch(() => { if (active) setReport(null); });
    return () => { active = false; };
  }, [runId]);
  if (!report) return null;

  const recheck = async (candidateId: string) => {
    setError(""); setBusy(candidateId);
    try {
      const started = await api.startBatch(recheckRequest(report, candidateId)) as { run_id?: string };
      if (started.run_id) onOpenRun(started.run_id);
    } catch (reason) {
      setError(reason instanceof Error && reason.message ? reason.message : t("모바일 Run을 시작하지 못했습니다."));
    } finally {
      setBusy(null);
    }
  };

  const { app, runtime, verification } = report;
  const sdk = app.min_sdk != null || app.target_sdk != null ? `${app.min_sdk ?? "?"} → ${app.target_sdk ?? "?"}` : "—";
  return (
    <div className="mx-auto grid w-full max-w-[1440px] gap-4 px-6 pt-4">
      <Panel title={t("모바일 앱 점검")} fit>
        <div className="grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-x-6 gap-y-3 px-4 py-3">
          <Fact label={t("패키지")}>{app.package_name ?? "—"}</Fact>
          <Fact label={t("버전")}>{app.version_name ?? "—"}</Fact>
          <Fact label={t("SDK (최소 → 대상)")}>{sdk}</Fact>
          <Fact label={t("기기")}>{app.device_ref ?? "—"}</Fact>
          <Fact label={t("APK SHA-256")}><span title={app.apk_sha256 ?? undefined}>{shortDigest(app.apk_sha256)}</span></Fact>
          <Fact label={t("실행 관찰")}>{runtime ? (runtime.foreground_observed ? t("전면 실행 확인") : runtime.launched ? t("실행 요청됨") : t("관찰 없음")) : "—"}</Fact>
        </div>
        <div className="flex flex-wrap gap-2 border-t border-border px-4 py-3" role="group" aria-label={t("심각도")}>
          {SEVERITIES.map((level) => (
            <div key={level} className="flex min-w-28 flex-1 items-baseline justify-between gap-2 rounded-lg border border-border px-3 py-2">
              <SeverityBadge level={level} /><b className="text-xl font-medium tabular-nums">{report.counts[level] ?? 0}</b>
            </div>
          ))}
        </div>
      </Panel>

      <Panel title={t("매니페스트 분석")} fit><RowTable rows={report.manifest} empty={t("분석한 항목이 없습니다.")} /></Panel>
      <Panel title={t("코드 신호")} fit><RowTable rows={report.code} empty={t("코드에서 관찰된 신호가 없습니다.")} /></Panel>

      <div className="grid gap-4 @4xl:grid-cols-2">
        <Panel title={t("요청 권한")} fit>
          {report.permissions.length ? (
            <ul className="m-0 list-none p-0 text-[13px]">{report.permissions.map((item) => (
              <li key={item.name} className="flex items-center gap-3 border-t border-border px-4 py-1.5 first:border-t-0"><SeverityBadge level={item.severity} /><span className="min-w-0 break-all">{item.name}</span></li>
            ))}</ul>
          ) : <p className="m-0 px-4 py-3 text-sm text-muted-foreground">{t("요청한 권한이 없습니다.")}</p>}
        </Panel>
        <Panel title={t("외부 노출 컴포넌트")} fit>
          {report.components.length ? (
            <ul className="m-0 list-none p-0 text-[13px]">{report.components.map((item) => (
              <li key={item.name} className="flex items-center gap-3 border-t border-border px-4 py-1.5 first:border-t-0"><span className="min-w-0 break-all">{item.name}</span>{item.kind && <Badge>{item.kind}</Badge>}</li>
            ))}</ul>
          ) : <p className="m-0 px-4 py-3 text-sm text-muted-foreground">{t("노출된 컴포넌트가 없습니다.")}</p>}
        </Panel>
      </div>

      <Panel title={t("검토 후보")} fit>
        {report.review_candidates.length ? (
          <ul className="m-0 list-none p-0 text-[13px]">{report.review_candidates.map((item) => (
            <li key={item.id} className="flex items-start justify-between gap-4 border-t border-border px-4 py-2.5 first:border-t-0">
              <div className="min-w-0"><div className="font-medium">{t(item.title)}</div><div className="text-xs text-muted-foreground">{t(item.rationale)}</div></div>
              <Button type="button" variant="outline" size="sm" disabled={!item.recheck_available || busy !== null} onClick={() => void recheck(item.id)}>
                {busy === item.id ? t("시작하는 중…") : t("다시 확인")}
              </Button>
            </li>
          ))}</ul>
        ) : <p className="m-0 px-4 py-3 text-sm text-muted-foreground">{t("검토가 필요한 항목이 없습니다.")}</p>}
        {error && <p role="alert" className="m-0 border-t border-border px-4 py-2 text-sm text-destructive">{error}</p>}
        {verification && (
          <div className="border-t border-border px-4 py-2.5 text-[13px]">
            <div className="font-medium">{verification.candidate_id} · {verification.status}</div>
            {verification.reason && <div className="text-xs text-muted-foreground">{verification.reason}</div>}
            {verification.missing_evidence.length > 0 && <div className="text-xs text-muted-foreground">{t("부족한 증거")}: {verification.missing_evidence.join(", ")}</div>}
          </div>
        )}
      </Panel>
    </div>
  );
}
