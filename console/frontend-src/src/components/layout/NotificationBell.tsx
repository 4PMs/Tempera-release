import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Bell, BellOff, Check, CheckCheck, ExternalLink, Settings2, ChevronRight } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { toast } from "@/components/ui/sonner";
import { Button, Dropdown } from "@/components/ui/kit";
import { ScrollArea } from "@/components/ui/shadcn/scroll-area";
import { Switch } from "@/components/ui/shadcn/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/shadcn/toggle-group";
import { api } from "../../api/client";
import { formatRelativeTime, shortRunId } from "../../utils/format";
import { ALERTS_CHANGED_EVENT } from "../alerts/useAlerts";
import { alertFromRow, ruleLabel, RULE_LABEL, type Alert, type AlertRow, ruleTitle } from "../alerts/alertFeed";
import { SeverityBadge } from "../alerts/SeverityBadge";
import { headerIconButton } from "./headerButton";
import { ExternalNotificationsDialog } from "./ExternalNotificationsDialog";
import { announce, buildNotifications, DEFAULT_PREFS, HOURS, isUnread, markSeen, pruneSeen, unreadOf, type BellPrefs, type Level, type Notification } from "./notificationModel";

const STORAGE_KEY = "tempera-bell-v1";
const POLL_MS = 30_000;
/** The bell lists the worst groups; the rest is a number and a link, so it never becomes a second Alerts page. */
const LIST_MAX = 12;
const HOURS_LABEL: Record<number, string> = { 24: "24시간", 168: "7일", 720: "30일" };
const LEVEL_LABEL: Record<Level, string> = { critical: "치명적만", high: "높음 이상", all: "전체" };

type Stored = { prefs: BellPrefs; seen: Record<string, number> };
const load = (): Stored => {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null") as Partial<Stored> | null;
    return { prefs: { ...DEFAULT_PREFS, ...(raw?.prefs ?? {}) }, seen: raw?.seen ?? {} };
  } catch { return { prefs: DEFAULT_PREFS, seen: {} }; }
};

/** The unhandled alerts of the last day, asked again every half minute while the tab is open, when the Runs change, and when an alert is handled anywhere. */
function useRecentAlerts(refreshKey: string, hours: number) {
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [tick, setTick] = useState(0);
  const since = useMemo(() => new Date(Date.now() - hours * 3_600_000).toISOString(), [tick, refreshKey, hours]);
  useEffect(() => {
    let stale = false;
    api.getAlerts({ status: "new", since, limit: 500 })
      .then((feed: { alerts: AlertRow[] }) => { if (!stale) { setAlerts(feed.alerts.map(alertFromRow)); setLoaded(true); } })
      .catch(() => undefined);
    return () => { stale = true; };
  }, [since]);
  useEffect(() => {
    const again = () => setTick((value) => value + 1);
    const timer = window.setInterval(() => { if (!document.hidden) again(); }, POLL_MS);
    window.addEventListener(ALERTS_CHANGED_EVENT, again);
    return () => { window.clearInterval(timer); window.removeEventListener(ALERTS_CHANGED_EVENT, again); };
  }, []);
  return { alerts, loaded };
}

/**
 * The bell: what needs a person, and nothing else. See notificationModel.ts for what it leaves out. Reading a notification only quiets the badge;
 * "확인" acknowledges its alerts for everyone (the same state the Alerts page shows), so they leave the bell for good.
 */
export function NotificationBell({ refreshKey, onOpenAlerts, onOpenRun }: { refreshKey: string; onOpenAlerts: (rule?: string) => void; onOpenRun: (runId: string) => void }) {
  const [state, setState] = useState<Stored>(load);
  const { alerts, loaded } = useRecentAlerts(refreshKey, state.prefs.hours);
  const [open, setOpen] = useState(false);
  const [settings, setSettings] = useState(false);
  const [external, setExternal] = useState(false);
  const known = useRef<Set<string> | null>(null);
  const save = useCallback((next: Stored) => { setState(next); try { localStorage.setItem(STORAGE_KEY, JSON.stringify(next)); } catch { /* storage unavailable */ } }, []);

  const items = useMemo(() => buildNotifications(alerts, state.prefs), [alerts, state.prefs]);
  const unread = useMemo(() => unreadOf(items, state.seen), [items, state.seen]);
  const hidden = alerts.length - items.reduce((sum, item) => sum + item.count, 0);
  const critical = unread.some((item) => item.severity === "critical");

  useEffect(() => {
    if (!loaded) return;
    const { fresh, next } = announce(known.current, items);
    known.current = next;
    if (!fresh.length) return;
    const [first] = fresh;
    toast.error(fresh.length === 1 ? `${ruleTitle(first.ruleId, first.roeCodes, t)} · ${first.scenario}` : t("치명적 실행경고 {n}건", { n: fresh.length }), {
      id: "bell-critical", duration: 10_000, action: { label: t("열기"), onClick: () => { setOpen(true); } },
    });
  }, [items, loaded]);
  useEffect(() => { if (loaded && (items.length || Object.keys(state.seen).length)) { const pruned = pruneSeen(state.seen, items); if (Object.keys(pruned).length !== Object.keys(state.seen).length) save({ ...state, seen: pruned }); } }, [items, state, save, loaded]);

  const read = (list: Notification[]) => save({ ...state, seen: markSeen(state.seen, list) });
  const acknowledge = async (item: Notification) => {
    try { await api.setAlertState({ alert_ids: item.alertIds, action: "acknowledge" }); window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT)); } catch { toast.error(t("확인 처리하지 못했습니다.")); }
  };
  const toggleRule = (ruleId: string, on: boolean) => save({ ...state, prefs: { ...state.prefs, muted: on ? state.prefs.muted.filter((id) => id !== ruleId) : [...state.prefs.muted, ruleId] } });
  const mute = (item: Notification) => { save({ ...state, prefs: { ...state.prefs, muted: [...new Set([...state.prefs.muted, item.ruleId])] } }); toast(t("{rule} 알림을 껐습니다.", { rule: ruleLabel(item.ruleId) }), { action: { label: t("되돌리기"), onClick: () => toggleRule(item.ruleId, true) } }); };

  return (
    <>
    <Dropdown
      open={open}
      closeReasons={["clickAway", "escapeKey", "toggleClick", "tabKey", "offScreen"]}
      onRequestOpen={() => setOpen(true)}
      onRequestClose={() => { setOpen(false); setSettings(false); }}
      toggle={
        <Button
          appearance="subtle"
          className="h-9 md:h-[30px]"
          aria-label={unread.length ? t("알림 {n}건", { n: unread.length }) : t("알림")}
          label={
            <span className="relative inline-flex">
              <Bell size={18} />
              {unread.length > 0 && (
                <span className={cn("absolute -right-2 -top-2 grid min-w-4 place-items-center rounded-full px-1 text-xs font-medium leading-4 text-white tabular-nums", critical ? "bg-destructive-solid" : "bg-primary")}>{unread.length > 9 ? "9+" : unread.length}</span>
              )}
            </span>
          }
        />
      }
    >
      <div className="w-[min(25rem,calc(100vw-1rem))]">
        <div className="flex items-center gap-1 border-b border-border px-3 py-2">
          <h2 className="m-0 flex-1 text-sm font-semibold">{settings ? t("표시 설정") : t("알림")}{!settings && unread.length > 0 && <span className="ml-1.5 text-xs font-normal text-muted-foreground">{t("안 읽음 {n}", { n: unread.length })}</span>}</h2>
          {!settings && <button type="button" className={cn(headerIconButton, "size-8")} aria-label={t("모두 읽음")} title={t("모두 읽음")} disabled={!unread.length} onClick={() => read(items)}><CheckCheck /></button>}
          <button type="button" className={cn(headerIconButton, "size-8")} aria-label={t("표시 설정")} title={t("표시 설정")} aria-pressed={settings} onClick={() => setSettings((value) => !value)}><Settings2 /></button>
        </div>

        {settings ? (
          <div className="flex flex-col gap-4 p-3">
            <p className="m-0 text-xs text-muted-foreground">{t("이 브라우저에만 저장됩니다")}</p>
            <button type="button" onClick={() => setExternal(true)} className="flex w-full items-center justify-between rounded-md border border-border bg-card px-3 py-2 text-left text-sm font-medium shadow-none hover:bg-accent">{t("외부 알림 채널")}<ChevronRight className="size-4 text-muted-foreground" /></button>
            <div className="flex flex-col gap-1.5">
              <span className="text-xs font-medium text-muted-foreground">{t("표시할 심각도")}</span>
              <ToggleGroup type="single" variant="outline" size="sm" value={state.prefs.level} onValueChange={(value) => value && save({ ...state, prefs: { ...state.prefs, level: value as Level } })} aria-label={t("표시할 심각도")}>
                {(Object.keys(LEVEL_LABEL) as Level[]).map((level) => <ToggleGroupItem key={level} value={level}>{t(LEVEL_LABEL[level])}</ToggleGroupItem>)}
              </ToggleGroup>
            </div>
            <div className="flex flex-col gap-1.5">
              <span className="text-xs font-medium text-muted-foreground">{t("대상 기간")}</span>
              <ToggleGroup type="single" variant="outline" size="sm" value={String(state.prefs.hours)} onValueChange={(value) => value && save({ ...state, prefs: { ...state.prefs, hours: Number(value) } })} aria-label={t("대상 기간")}>
                {HOURS.map((hours) => <ToggleGroupItem key={hours} value={String(hours)}>{t(HOURS_LABEL[hours])}</ToggleGroupItem>)}
              </ToggleGroup>
            </div>
            <div className="flex flex-col gap-1">
              <span className="text-xs font-medium text-muted-foreground">{t("알릴 규칙")}</span>
              {Object.keys(RULE_LABEL).map((ruleId) => (
                <label key={ruleId} className="flex items-center justify-between gap-3 py-1 text-sm">
                  {t(RULE_LABEL[ruleId])}
                  <Switch checked={!state.prefs.muted.includes(ruleId)} onCheckedChange={(on) => toggleRule(ruleId, on)} aria-label={t(RULE_LABEL[ruleId])} />
                </label>
              ))}
            </div>
          </div>
        ) : (
          <>
            <ScrollArea className="[&_[data-slot=scroll-area-viewport]]:max-h-[380px]">
              {items.length === 0 ? (
                <div className="flex flex-col items-center gap-2 px-6 py-10 text-center text-sm text-muted-foreground"><BellOff className="size-5" />{t("처리할 알림이 없습니다.")}</div>
              ) : (
                <ul className="m-0 list-none p-0">
                  {items.slice(0, LIST_MAX).map((item) => {
                    const fresh = isUnread(item, state.seen);
                    return (
                      <li key={item.key} className={cn("group relative flex gap-2 border-b border-border px-3 py-2.5 last:border-b-0 hover:bg-accent/50", !fresh && "text-muted-foreground")}>
                        {fresh && <i className="absolute left-0 top-0 h-full w-0.5 bg-primary" aria-hidden />}
                        <button type="button" className="flex min-w-0 flex-1 flex-col items-start gap-1 border-0 bg-transparent p-0 text-left shadow-none" onClick={() => { read([item]); setOpen(false); onOpenAlerts(item.ruleId); }}>
                          <span className="flex w-full items-center gap-2">
                            <SeverityBadge severity={item.severity} />
                            <span className={cn("min-w-0 flex-1 truncate text-sm", fresh ? "font-medium text-foreground" : "")}>{ruleTitle(item.ruleId, item.roeCodes, t)}{item.count > 1 && <span className="ml-1.5 text-xs tabular-nums text-muted-foreground">×{item.count}</span>}</span>
                            <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{formatRelativeTime(item.lastAt)}</span>
                          </span>
                          <span className="w-full truncate text-xs text-muted-foreground">{item.scenario} · {shortRunId(item.runId)}</span>
                        </button>
                        <span className="pointer-events-none absolute right-2 top-1.5 flex items-center gap-0.5 rounded-md border border-border bg-popover p-0.5 opacity-0 shadow-sm transition-opacity focus-within:pointer-events-auto focus-within:opacity-100 group-hover:pointer-events-auto group-hover:opacity-100">
                          <button type="button" className={cn(headerIconButton, "size-7")} aria-label={t("Run 열기")} title={t("Run 열기")} onClick={() => { read([item]); setOpen(false); onOpenRun(item.runId); }}><ExternalLink /></button>
                          <button type="button" className={cn(headerIconButton, "size-7")} aria-label={t("확인 처리")} title={t("확인 처리: 모두에게 처리됨으로 표시합니다")} onClick={() => void acknowledge(item)}><Check /></button>
                          <button type="button" className={cn(headerIconButton, "size-7")} aria-label={t("이 규칙 알림 끄기")} title={t("이 규칙 알림 끄기")} onClick={() => mute(item)}><BellOff /></button>
                        </span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </ScrollArea>
            <div className="flex items-center justify-between gap-2 border-t border-border px-3 py-2 text-xs text-muted-foreground">
              <span>{items.length > LIST_MAX ? t("외 {n}개 묶음", { n: items.length - LIST_MAX }) : hidden > 0 ? t("{level} · {n}건 숨김", { level: t(LEVEL_LABEL[state.prefs.level]), n: hidden }) : t(LEVEL_LABEL[state.prefs.level])}</span>
              <button type="button" className="border-0 bg-transparent p-0 text-xs font-medium text-primary shadow-none hover:underline" onClick={() => { setOpen(false); onOpenAlerts(); }}>{t("agent 실행경고에서 모두 보기")}</button>
            </div>
          </>
        )}
      </div>
    </Dropdown>
    <ExternalNotificationsDialog open={external} onOpenChange={setExternal} />
    </>
  );
}
