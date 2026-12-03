import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { shortRunId, stepNo } from "../../utils/format";
import { AddToCaseDialog } from "../cases/AddToCaseDialog";
import { CASE_STATUS_LABEL, NEXT_STEP, type Case, type CaseStatus } from "../cases/caseFeed";
import { NewCaseDialog } from "../cases/NewCaseDialog";
import { alertTitle, caseTitle, ruleLabel, type Alert } from "./alertFeed";

export const STATUS_TONE: Record<CaseStatus, Tone> = { open: "neutral", investigating: "brand", resolved: "success" };

/** The name an caseItem made from this alert starts with: its rule and its step. */
export const defaultCaseTitle = (alerts: Alert[]) =>
  alerts.length === 1 ? `${alertTitle(alerts[0], t)} · ${shortRunId(alerts[0].event.runId)}#${stepNo(alerts[0].event.seq)}` : caseTitle(alerts, (id) => t(ruleLabel(id)), (item) => `${shortRunId(item.event.runId)}#${stepNo(item.event.seq)}`, (rule, count) => t("{rule} 외 {n}건", { rule, n: count - 1 }), (count) => t("실행경고 {n}건", { n: count }));

/**
 * What an alert is part of. Part of nothing yet: make an caseItem from it or add it to one that is going. Part of one: its name
 * (which opens it), its status, the step it can take next, and moving the alert to another. Notes and history live on the caseItem's page.
 * `onChanged` tells the list to ask again, so the alert's status follows.
 */
export function CasePanel({ alert, onChanged, onOpenCase }: { alert: Alert; onChanged: () => void; onOpenCase: (caseId: string) => void }) {
  const [caseItem, setCase] = useState<Case | null>(null);
  const [creating, setCreating] = useState(false);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setCase(null);
    setFailed(false);
    if (!alert.caseId) return;
    let stale = false;
    api.getCase(alert.caseId).then((next: Case) => { if (!stale) setCase(next); }).catch(() => { if (!stale) setFailed(true); });
    return () => { stale = true; };
  }, [alert.id, alert.caseId]);

  const step = async (action: "start" | "resolve" | "reopen") => {
    if (!caseItem) return;
    setBusy(true);
    setFailed(false);
    try {
      setCase(await api.transitionCase(caseItem.case_id, { action }));
      onChanged();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  const dialogs = (
    <>
      <NewCaseDialog open={creating} onOpenChange={setCreating} defaultTitle={defaultCaseTitle([alert])} count={1} onCreate={async (title, description) => { await api.createCase({ title, description: description || undefined, alert_ids: [alert.id] }); onChanged(); }} />
      <AddToCaseDialog open={adding} onOpenChange={setAdding} alertIds={[alert.id]} fromId={alert.caseId} onDone={onChanged} onCreateNew={alert.caseId ? undefined : () => { setAdding(false); setCreating(true); }} />
    </>
  );

  if (alert.caseId) {
    if (!caseItem) return <p className="m-0 text-sm text-muted-foreground">{failed ? t("경고 메모를 불러오지 못했습니다.") : "…"}</p>;
    const next = NEXT_STEP[caseItem.status];
    return (
      <div className="flex flex-col gap-3 rounded-lg border border-border bg-card p-3">
        <div className="flex items-start justify-between gap-2">
          <button type="button" onClick={() => onOpenCase(caseItem.case_id)} className="min-w-0 border-0 bg-transparent p-0 text-left text-sm font-medium text-primary shadow-none hover:underline">{caseItem.title}</button>
          <Badge tone={STATUS_TONE[caseItem.status]}>{t(CASE_STATUS_LABEL[caseItem.status])}</Badge>
        </div>
        <div className="text-xs text-muted-foreground">{t("실행경고 {n}건", { n: caseItem.alert_ids.length })}</div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" disabled={busy} onClick={() => void step(next.action)}>
            {t(next.label)}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => onOpenCase(caseItem.case_id)}>{t("경고 메모 보기")}</Button>
          <Button size="sm" variant="ghost" onClick={() => setAdding(true)}>{t("다른 경고 메모로 옮기기")}</Button>
        </div>
        {failed && <p className="m-0 text-xs text-destructive">{t("처리하지 못했습니다.")}</p>}
        {dialogs}
      </div>
    );
  }

  return (
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant="outline" onClick={() => setCreating(true)}>{t("경고 메모 만들기")}</Button>
      <Button size="sm" variant="ghost" onClick={() => setAdding(true)}>{t("기존 경고 메모에 추가")}</Button>
      {dialogs}
    </div>
  );
}
