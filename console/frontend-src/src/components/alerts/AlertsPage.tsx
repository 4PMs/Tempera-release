import { useCallback, useMemo, useState } from "react";
import { t } from "@/i18n";
import { EmptyState } from "@/components/ui/empty-state";
import { FacetSelect, type FacetOption } from "@/components/ui/facet-select";
import { Message, Search } from "@/components/ui/kit";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { api } from "../../api/client";
import { PAGE_BODY } from "../layout/PageHeader";
import { PageToolbar } from "../layout/PageToolbar";
import { SEVERITY_LABEL } from "../attack/caseMeta";
import { Bell } from "@/components/ui/icons";
import { ExternalNotificationsDialog } from "../layout/ExternalNotificationsDialog";
import { MoreFilters } from "./MoreFilters";
import { AlertKpis, type AlertKpiTarget } from "./AlertKpis";
import { ALERT_STATUS_LABEL, SEVERITY_ORDER, VERDICT_LABEL, ruleLabel, sortAlerts, trendByRule, type Alert, type AlertStatus } from "./alertFeed";
import { NewCaseDialog } from "../cases/NewCaseDialog";
import { AlertSheet } from "./AlertSheet";
import { defaultCaseTitle } from "./CasePanel";
import { AlertTrendCard } from "./AlertTrendCard";
import { AlertsTable } from "./AlertsTable";
import { useAlerts } from "./useAlerts";
import { useRuleConditions } from "./useRuleConditions";

/** The state tabs say the state in one word; the long names are for the places that stand alone (the table, the sheet). */
const STATUS_TAB: Record<AlertStatus, string> = { new: "신규", acknowledged: "확인됨", escalated: "경고 메모" };

const matches = (alert: Alert, query: string) => {
  if (!query) return true;
  const { event } = alert;
  return [t(ruleLabel(alert.ruleId)), event.runId, event.scenario, event.model, event.path, event.method, event.thought, event.techniqueName].some((field) => field?.toLowerCase().includes(query));
};

const optionsOf = (alerts: Alert[], pick: (alert: Alert) => string, label: (value: string) => string = (value) => value): FacetOption[] => {
  const counts = new Map<string, number>();
  for (const alert of alerts) counts.set(pick(alert), (counts.get(pick(alert)) ?? 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([value, count]) => ({ value, label: label(value), count }));
};

/**
 * Alerts, laid out as Kibana's Security Alerts page is and built from shadcn's dashboard blocks: filters on top (status, severity and
 * what the alert is about), two chart cards that follow them (stacked bars per day and a donut), then the data table with a Group by. The alert you open is a sheet on the side, its body the evidence of its kind.
 */
export function AlertsPage({ onOpenRun, onOpenCase, initialRule = "", initialSeverity = "" }: { onOpenRun: (runId: string, seq?: number) => void; onOpenCase: (caseId: string) => void; initialRule?: string; initialSeverity?: string }) {
  const { alerts, loading, failed, truncated, total, act, judge, refresh } = useAlerts("", true);
  const [query, setQuery] = useState("");
  const [statuses, setStatuses] = useState<Set<string>>(new Set(["new"]));
  const [severities, setSeverities] = useState<Set<string>>(new Set(initialSeverity ? [initialSeverity] : []));
  const [rules, setRules] = useState<Set<string>>(new Set(initialRule ? [initialRule] : []));
  const [models, setModels] = useState<Set<string>>(new Set());
  const [scenarios, setScenarios] = useState<Set<string>>(new Set());
  const [verdicts, setVerdicts] = useState<Set<string>>(new Set());
  const [notifying, setNotifying] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  // The open alert is looked up in the current list, so its status and caseItem follow every change.
  const open = useMemo(() => alerts.find((alert) => alert.id === openId) ?? null, [alerts, openId]);
  const [busy, setBusy] = useState(false);
  // Alerts chosen in the table to make an caseItem from. Those already in one are left out: an alert is in one caseItem at a time.
  const [drafting, setDrafting] = useState<Alert[] | null>(null);
  const free = useMemo(() => (drafting ?? []).filter((alert) => alert.status !== "escalated"), [drafting]);

  const needle = query.trim().toLowerCase();
  const inScope = useMemo(
    () => sortAlerts(alerts.filter((alert) => (statuses.size === 0 || statuses.has(alert.status)) && (severities.size === 0 || severities.has(alert.severity)) && (rules.size === 0 || rules.has(alert.ruleId))
      && (models.size === 0 || models.has(alert.event.model)) && (scenarios.size === 0 || scenarios.has(alert.event.scenario)) && (verdicts.size === 0 || verdicts.has(alert.verdict ?? "none")) && matches(alert, needle))),
    [alerts, statuses, severities, rules, models, scenarios, verdicts, needle],
  );
  const trend = useMemo(() => trendByRule(inScope), [inScope]);

  // A card opens the list it counts: its status and, for a severity, that severity.
  const openKpi = (target: AlertKpiTarget) => {
    setStatuses(new Set([target === "acknowledged" ? "acknowledged" : "new"]));
    setSeverities(new Set(target === "critical" || target === "high" ? [target] : []));
  };
  const statusOptions = (["new", "acknowledged", "escalated"] as const).map((value) => ({ value, label: t(ALERT_STATUS_LABEL[value]), count: alerts.filter((alert) => alert.status === value).length }));
  const severityOptions = SEVERITY_ORDER.map((value) => ({ value, label: t(SEVERITY_LABEL[value]), count: alerts.filter((alert) => alert.severity === value).length }));
  const conditions = useRuleConditions();
  const ruleOptions = useMemo(() => optionsOf(alerts, (alert) => alert.ruleId, (value) => t(ruleLabel(value))).map((option) => ({ ...option, title: conditions[option.value] })), [alerts, conditions]);
  const modelOptions = useMemo(() => optionsOf(alerts, (alert) => alert.event.model), [alerts]);
  const scenarioOptions = useMemo(() => optionsOf(alerts, (alert) => alert.event.scenario), [alerts]);

  const verdictOptions = (["true_positive", "false_positive", "none"] as const).map((value) => ({ value, label: value === "none" ? t("미판정") : t(VERDICT_LABEL[value]), count: alerts.filter((alert) => (alert.verdict ?? "none") === value).length }));
  const decide = useCallback(async (ids: string[], verdict: "true_positive" | "false_positive" | "none") => {
    setBusy(true);
    try { await judge(ids, verdict); } finally { setBusy(false); }
  }, [judge]);

  const run = useCallback(async (ids: string[], action: "acknowledge" | "reopen") => {
    setBusy(true);
    try {
      await act(ids, action);
      setOpenId(null);
    } finally {
      setBusy(false);
    }
  }, [act]);

  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("agent 실행경고")}>
      <div className={cn(PAGE_BODY, "gap-4")}>
        <PageToolbar>
          <Segmented<string>
            role="tablist"
            size="sm"
            label={t("처리 상태")}
            value={statuses.size === 1 ? [...statuses][0] : "all"}
            onChange={(next) => setStatuses(next === "all" ? new Set() : new Set([next]))}
            options={[{ value: "all", label: t("전체"), count: alerts.length }, ...statusOptions.map((option) => ({ value: option.value, label: t(STATUS_TAB[option.value]), count: option.count }))]}
          />
          <Search inline value={query} onChange={(_event: unknown, data: { value: string }) => setQuery(data.value)} placeholder={t("실행경고 검색")} style={{ width: 180, flex: "none" }} />
          <FacetSelect width={112} label={t("규칙")} options={ruleOptions} selected={rules} onChange={setRules} />
          <MoreFilters groups={[
            { title: t("심각도"), options: severityOptions, selected: severities, onChange: setSeverities },
            { title: t("모델"), options: modelOptions.length > 1 ? modelOptions : [], selected: models, onChange: setModels },
            { title: t("시나리오"), options: scenarioOptions.length > 1 ? scenarioOptions : [], selected: scenarios, onChange: setScenarios },
            { title: t("정오탐"), options: verdictOptions, selected: verdicts, onChange: setVerdicts },
          ]} />
        </PageToolbar>

        {loading && alerts.length === 0 ? (
          <div className="grid gap-4"><Skeleton className="h-64 w-full rounded-lg" /><Skeleton className="h-72 w-full rounded-lg" /></div>
        ) : alerts.length === 0 ? (
          <EmptyState>{failed ? t("실행경고를 불러오지 못했습니다.") : t("이 범위에는 실행경고를 일으킨 행동이 없습니다.")}</EmptyState>
        ) : (
          <>
            <AlertKpis alerts={alerts} onOpen={openKpi} />
            {failed && <Message type="warning">{t("실행경고를 새로 불러오지 못했습니다. 아래는 이전에 불러온 내용입니다.")}</Message>}
            <AlertTrendCard trend={trend} />
            <AlertsTable alerts={inScope} busy={busy} openId={open?.id} onOpen={(alert) => setOpenId(alert.id)} onAct={(ids, action) => void run(ids, action)} onJudge={(ids, verdict) => void decide(ids, verdict)} onMakeCase={setDrafting} onOpenRun={onOpenRun} onRefresh={refresh} mixedStatus={statuses.size !== 1} extraActions={<button type="button" onClick={() => setNotifying(true)} aria-label={t("외부 알림 채널")} title={t("외부 알림 채널")} className="grid size-8 place-items-center rounded-lg border border-input bg-background text-muted-foreground shadow-none hover:bg-accent hover:text-foreground"><Bell className="size-4" aria-hidden /></button>} />
            {truncated && <p className="m-0 text-xs text-muted-foreground">{t("전체 {total}건 중 최신 {n}건만 가져왔습니다.", { total, n: alerts.length })}</p>}
          </>
        )}

        <NewCaseDialog open={drafting != null && free.length > 0} onOpenChange={(next) => { if (!next) setDrafting(null); }} defaultTitle={defaultCaseTitle(free)} count={free.length} skipped={(drafting?.length ?? 0) - free.length} onCreate={async (title, description) => { await api.createCase({ title, description: description || undefined, alert_ids: free.map((alert) => alert.id) }); refresh(); }} />
        <ExternalNotificationsDialog open={notifying} onOpenChange={setNotifying} />
        <AlertSheet alert={open} busy={busy} onClose={() => setOpenId(null)} onAct={(action) => open && void run([open.id], action)} onChanged={refresh} onOpenRun={onOpenRun} onOpenCase={onOpenCase} />
      </div>
    </main>
  );
}
