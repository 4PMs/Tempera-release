import { useState } from "react";
import { Breadcrumbs, Button, Heading, TabBar } from "@/components/ui/kit";
import { t } from "@/i18n";
import type { AnalysisView } from "../../app/routes";

export const VIEW_LABEL: Record<AnalysisView, string> = { overview: "요약", flow: "공격 흐름", trace: "에이전트 단계", findings: "취약점 항목", evidence: "증거", replay: "영상·캡처", report: "리포트" };

export function RunAnalysisHeader({ runId, title, view, onView, onBack }: { runId: string; title: string; view: AnalysisView; onView: (view: AnalysisView) => void; onBack: () => void }) {
  const [copied, setCopied] = useState(false);
  const copy = () => { void navigator.clipboard?.writeText(runId); setCopied(true); window.setTimeout(() => setCopied(false), 1500); };
  return <header className="mx-auto flex w-full max-w-[1440px] flex-col gap-2 px-4 pt-3 md:px-6">
    <Breadcrumbs onClick={(event: { preventDefault: () => void }, data: { to: string }) => { event.preventDefault(); if (data.to === "#list") onBack(); }}>
      <Breadcrumbs.Item label={t("Run 목록")} to="#list" /><Breadcrumbs.Item label={title} to="#current" />
    </Breadcrumbs>
    <div className="flex flex-wrap items-center justify-between gap-3"><div className="min-w-0">
      <div className="flex items-center gap-2"><Heading level={2} style={{ margin: 0 }}>{title}</Heading></div>
      <p className="m-0 mt-1 flex items-center gap-2 font-mono text-xs opacity-70">{runId}<Button appearance="subtle" label={copied ? t("복사됨") : t("복사")} onClick={copy} /></p>
    </div></div>
    <TabBar activeTabId={view} onChange={(_event: unknown, change: { selectedTabId?: string }) => onView(String(change.selectedTabId) as AnalysisView)}>
      {(Object.keys(VIEW_LABEL) as AnalysisView[]).map((id) => <TabBar.Tab key={id} tabId={id} label={t(VIEW_LABEL[id])} />)}
    </TabBar>
  </header>;
}
