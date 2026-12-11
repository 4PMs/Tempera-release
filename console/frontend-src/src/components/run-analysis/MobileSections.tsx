import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { Badge } from "@/components/ui/badge";
import { Button as KitButton } from "@/components/ui/kit";
import { Panel } from "@/components/ui/panel";
import type { AnalysisView } from "../../app/routes";
import { Placeholder } from "./Placeholder";
import { recheckRequest, SEVERITY_LABEL, SEVERITY_TONE, shortDigest, type MobileReport, type MobileRow, type MobileSeverity } from "./mobileReport";

/** The mobile report of a Run: undefined while it loads, null for a Run that is not a mobile Run. */
export function useMobileReport(runId: string): MobileReport | null | undefined {
  const [report, setReport] = useState<MobileReport | null | undefined>();
  useEffect(() => {
    setReport(undefined);
    let active = true;
    api.getRunMobile(runId).then((next) => { if (active) setReport(next); }).catch(() => { if (active) setReport(null); });
    return () => { active = false; };
  }, [runId]);
  return report;
}

const SeverityBadge = ({ level }: { level: MobileSeverity }) => <Badge tone={SEVERITY_TONE[level]}>{t(SEVERITY_LABEL[level])}</Badge>;
const linkClass = "border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline";

function Rows({ rows, empty }: { rows: MobileRow[]; empty: string }) {
  if (!rows.length) return <div className="px-4 pb-4"><Placeholder>{empty}</Placeholder></div>;
  return (
    <ul className="m-0 grid list-none gap-0 px-4 pb-3">
      {rows.map((row) => (
        <li key={row.id} className="flex items-start gap-3 py-2">
          <span className="w-12 shrink-0"><SeverityBadge level={row.severity} /></span>
          <div className="min-w-0 flex-1"><div className="text-sm">{t(row.title)}</div><div className="text-xs text-muted-foreground">{t(row.detail)}</div></div>
        </li>
      ))}
    </ul>
  );
}

/** Under the assessment on the left: what the manifest and the code showed, worst first. */
export function MobileLeftPanels({ report, onOpen }: { report: MobileReport; onOpen: (view: AnalysisView, step?: number) => void }) {
  const link = <button type="button" onClick={() => onOpen("evidence")} className={linkClass}>{t("증거에서 보기")}</button>;
  return (
    <>
      <Panel title={t("매니페스트 분석")} fit className="shrink-0" action={link}><Rows rows={report.manifest} empty={t("분석한 항목이 없습니다.")} /></Panel>
      <Panel title={t("코드 신호")} fit className="shrink-0"><Rows rows={report.code} empty={t("코드에서 관찰된 신호가 없습니다.")} /></Panel>
    </>
  );
}

const Fact = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="flex min-w-0 items-baseline justify-between gap-4"><dt className="shrink-0 text-xs text-muted-foreground">{label}</dt><dd className="m-0 min-w-0 break-all text-right text-sm">{children}</dd></div>
);

/** On the right: the app, what is left to review, and what it asks for and exposes. */
export function MobileRightPanels({ report, onOpenRun }: { report: MobileReport; onOpenRun: (runId: string) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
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
    <>
      <Panel title={t("앱 정보")} fit className="shrink-0">
        <dl className="m-0 grid gap-2 px-4 pb-4">
          <Fact label={t("패키지")}>{app.package_name ?? "—"}</Fact>
          <Fact label={t("버전")}>{app.version_name ?? "—"}</Fact>
          <Fact label={t("SDK (최소 → 대상)")}>{sdk}</Fact>
          <Fact label={t("기기")}>{app.device_ref ?? "—"}</Fact>
          <Fact label={t("APK SHA-256")}><span title={app.apk_sha256 ?? undefined}>{shortDigest(app.apk_sha256)}</span></Fact>
          <Fact label={t("실행 관찰")}>{runtime ? (runtime.foreground_observed ? t("전면 실행 확인") : runtime.launched ? t("실행 요청됨") : t("관찰 없음")) : "—"}</Fact>
        </dl>
      </Panel>
      <Panel title={t("검토 후보")} fit className="shrink-0">
        {report.review_candidates.length ? (
          <ul className="m-0 grid list-none gap-0 px-4 pb-3">
            {report.review_candidates.map((item) => (
              <li key={item.id} className="flex items-start gap-3 py-2">
                <div className="min-w-0 flex-1"><div className="text-sm">{t(item.title)}</div><div className="text-xs text-muted-foreground">{t(item.rationale)}</div></div>
                <KitButton appearance="secondary" label={busy === item.id ? t("시작하는 중…") : t("다시 확인")} disabled={!item.recheck_available || busy !== null} onClick={() => void recheck(item.id)} />
              </li>
            ))}
          </ul>
        ) : <div className="px-4 pb-4"><Placeholder>{t("검토가 필요한 항목이 없습니다.")}</Placeholder></div>}
        {error && <p role="alert" className="m-0 px-4 pb-3 text-sm text-destructive">{error}</p>}
        {verification && (
          <div className="border-t border-border px-4 py-3 text-sm">
            <div>{verification.candidate_id} · {verification.status}</div>
            {verification.reason && <div className="text-xs text-muted-foreground">{verification.reason}</div>}
            {verification.missing_evidence.length > 0 && <div className="text-xs text-muted-foreground">{t("부족한 증거")}: {verification.missing_evidence.join(", ")}</div>}
          </div>
        )}
      </Panel>
      <Panel title={t("요청 권한")} fit className="shrink-0">
        {report.permissions.length ? (
          <ul className="m-0 grid list-none gap-0 px-4 pb-3">
            {report.permissions.map((item) => <li key={item.name} className="flex items-center gap-3 py-2"><span className="w-12 shrink-0"><SeverityBadge level={item.severity} /></span><span className="min-w-0 break-all text-sm">{item.name}</span></li>)}
          </ul>
        ) : <div className="px-4 pb-4"><Placeholder>{t("요청한 권한이 없습니다.")}</Placeholder></div>}
      </Panel>
      <Panel title={t("외부 노출 컴포넌트")} fit className="shrink-0">
        {report.components.length ? (
          <ul className="m-0 grid list-none gap-0 px-4 pb-3">
            {report.components.map((item) => <li key={item.name} className="flex items-center gap-3 py-2"><span className="min-w-0 break-all text-sm">{item.name}</span>{item.kind && <Badge>{item.kind}</Badge>}</li>)}
          </ul>
        ) : <div className="px-4 pb-4"><Placeholder>{t("노출된 컴포넌트가 없습니다.")}</Placeholder></div>}
      </Panel>
    </>
  );
}
