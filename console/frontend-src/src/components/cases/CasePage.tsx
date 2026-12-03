import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, ArrowRightLeft, Check, CirclePlus, MessageSquare, MoreHorizontal, NotebookPen, Pencil, Play, RotateCcw, SquareCheck, Trash2, X } from "@/components/ui/icons";
import { FilePen } from "lucide-react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/shadcn/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/shadcn/tabs";
import { Textarea } from "@/components/ui/shadcn/textarea";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Time } from "@/components/ui/time";
import { cn } from "@/lib/utils";
import { shortRunId } from "../../utils/format";
import { AlertLine } from "../alerts/AlertLine";
import { AlertSheet } from "../alerts/AlertSheet";
import { ALERT_STATUS_LABEL, alertFromRow, ruleLabel, type Alert, type AlertRow } from "../alerts/alertFeed";
import { STATUS_TONE } from "../alerts/CasePanel";
import { SeverityBadge } from "../alerts/SeverityBadge";
import { ALERTS_CHANGED_EVENT } from "../alerts/useAlerts";
import { PAGE_BODY } from "../layout/PageHeader";
import { AddToCaseDialog } from "./AddToCaseDialog";
import { CASE_STATUS_LABEL, NEXT_STEP, historyLine, type HistoryItem, type Case } from "./caseFeed";
import { stepNo } from "../../utils/format";

type Detail = Case & { alerts: AlertRow[] };

const HISTORY_ICON: Record<string, typeof Play> = { create: CirclePlus, add_alerts: CirclePlus, remove_alerts: Trash2, move_in: ArrowRightLeft, move_out: ArrowRightLeft, edit: FilePen, start: Play, resolve: SquareCheck, reopen: RotateCcw, note: MessageSquare };

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="m-0 min-w-0 break-words text-sm">{children}</dd>
    </div>
  );
}

/** A history row in the activity stream: an icon on the rail, what happened, what it was about, who and when. */
function Activity({ item }: { item: HistoryItem }) {
  const Icon = HISTORY_ICON[item.action] ?? Pencil;
  const line = historyLine(item, (key, vars) => t(key, vars));
  return (
    <li className="relative flex gap-3 pb-5 last:pb-0">
      <span className="absolute left-[13px] top-7 bottom-0 w-px bg-border last:hidden" aria-hidden />
      <span className="z-[1] grid size-7 shrink-0 place-items-center rounded-full border border-border bg-card text-muted-foreground"><Icon className="size-3.5" aria-hidden /></span>
      <div className="min-w-0 flex-1 pt-0.5">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
          <b className="font-medium">{line.title}</b>
          <span className="text-xs text-muted-foreground"><Time value={item.at} /> · {item.by}</span>
        </div>
        {line.text && <p className={cn("m-0 mt-1 break-words text-sm", item.action === "note" ? "rounded-md border border-border bg-card px-3 py-2" : "text-muted-foreground")}>{line.text}</p>}
      </div>
    </li>
  );
}

/**
 * One caseItem as a page, the way Kibana's case view is built: the name (editable) and the step it can take on top; to the left
 * the description and tabs for the activity (notes and everything that happened, newest first) and the alerts in it; to the right
 * its facts. An alert can be taken out of the caseItem or moved to another from its row.
 */
export function CasePage({ caseId, onBack, onOpenRun, onOpenCase }: {
  caseId: string;
  onBack: () => void;
  onOpenRun: (runId: string, seq?: number) => void;
  onOpenCase: (caseId: string) => void;
}) {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [editingTitle, setEditingTitle] = useState(false);
  const [title, setTitle] = useState("");
  const [editingDescription, setEditingDescription] = useState(false);
  const [description, setDescription] = useState("");
  const [note, setNote] = useState("");
  const [moving, setMoving] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);

  const load = useCallback(() => api.getCase(caseId).then((next: Detail) => { setDetail(next); setFailed(false); }).catch(() => setFailed(true)), [caseId]);
  useEffect(() => {
    setDetail(null);
    void load();
    window.addEventListener(ALERTS_CHANGED_EVENT, load);
    return () => window.removeEventListener(ALERTS_CHANGED_EVENT, load);
  }, [load]);

  const alerts = useMemo(() => (detail?.alerts ?? []).map(alertFromRow), [detail]);
  const open = alerts.find((alert) => alert.id === openId) ?? null;

  // Every change goes to the server and the answer replaces what is shown, so the page never claims more than the server kept.
  const apply = async (work: () => Promise<Detail>) => {
    setBusy(true);
    setFailed(false);
    try {
      setDetail(await work());
      window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT));
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  if (!detail) {
    return (
      <main className="flex-1 overflow-y-auto" aria-label={t("경고 메모")}>
        <div className={cn(PAGE_BODY, "gap-4")}>
          <div><Button variant="ghost" size="sm" onClick={onBack}><ArrowLeft />{t("경고 메모 목록")}</Button></div>
          {failed ? <EmptyState>{t("경고 메모를 불러오지 못했습니다.")}</EmptyState> : <Skeleton className="h-64 w-full rounded-lg" />}
        </div>
      </main>
    );
  }

  const next = NEXT_STEP[detail.status];
  const history = [...detail.history].reverse();

  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("경고 메모")}>
      <div className={cn(PAGE_BODY, "gap-4")}>
        <div><Button variant="ghost" size="sm" onClick={onBack}><ArrowLeft />{t("경고 메모 목록")}</Button></div>

        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            {editingTitle ? (
              <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); const value = title.trim(); if (value && value !== detail.title) void apply(() => api.updateCase(detail.case_id, { title: value })); setEditingTitle(false); }}>
                <Input value={title} maxLength={200} onChange={(event) => setTitle(event.target.value)} aria-label={t("이름")} className="h-9 text-base font-semibold" autoFocus />
                <Button type="submit" size="icon" variant="outline" aria-label={t("저장")} disabled={!title.trim()}><Check /></Button>
                <Button type="button" size="icon" variant="ghost" aria-label={t("취소")} onClick={() => setEditingTitle(false)}><X /></Button>
              </form>
            ) : (
              <div className="flex min-w-0 items-center gap-2">
                <h1 className="m-0 truncate text-xl font-semibold">{detail.title}</h1>
                <Button type="button" size="icon" variant="ghost" aria-label={t("이름 바꾸기")} onClick={() => { setTitle(detail.title); setEditingTitle(true); }}><Pencil /></Button>
              </div>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Badge tone={STATUS_TONE[detail.status]}>{t(CASE_STATUS_LABEL[detail.status])}</Badge>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void apply(() => api.transitionCase(detail.case_id, { action: next.action }))}>
              {next.action === "start" ? <Play /> : next.action === "resolve" ? <SquareCheck /> : <RotateCcw />}{t(next.label)}
            </Button>
          </div>
        </div>
        {failed && <p className="m-0 text-sm text-destructive">{t("처리하지 못했습니다.")}</p>}

        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
          <div className="flex min-w-0 flex-col gap-4">
            <Card>
              <CardHeader>
                <CardTitle>{t("설명")}</CardTitle>
                {!editingDescription && <CardAction><Button type="button" size="icon" variant="ghost" aria-label={t("설명 수정")} onClick={() => { setDescription(detail.description ?? ""); setEditingDescription(true); }}><Pencil /></Button></CardAction>}
              </CardHeader>
              <CardContent>
                {editingDescription ? (
                  <form className="grid gap-2" onSubmit={(event) => { event.preventDefault(); void apply(() => api.updateCase(detail.case_id, { description: description.trim() || null })); setEditingDescription(false); }}>
                    <Textarea value={description} rows={4} maxLength={4000} onChange={(event) => setDescription(event.target.value)} aria-label={t("설명")} autoFocus />
                    <div className="flex justify-end gap-2">
                      <Button type="button" size="sm" variant="outline" onClick={() => setEditingDescription(false)}>{t("취소")}</Button>
                      <Button type="submit" size="sm">{t("저장")}</Button>
                    </div>
                  </form>
                ) : detail.description ? <p className="m-0 whitespace-pre-wrap text-sm">{detail.description}</p> : <p className="m-0 text-sm text-muted-foreground">—</p>}
              </CardContent>
            </Card>

            <Tabs defaultValue="activity" className="gap-3">
              <TabsList>
                <TabsTrigger value="activity">{t("활동")}</TabsTrigger>
                <TabsTrigger value="alerts">{t("실행경고")}<span className="ml-1.5 rounded-full bg-muted-foreground/20 px-1.5 text-xs tabular-nums">{alerts.length}</span></TabsTrigger>
              </TabsList>

              <TabsContent value="activity" className="flex flex-col gap-4">
                <form className="grid gap-2" onSubmit={(event) => { event.preventDefault(); const value = note.trim(); if (value) { setNote(""); void apply(() => api.addCaseNote(detail.case_id, value)); } }}>
                  <Textarea value={note} rows={3} maxLength={4000} onChange={(event) => setNote(event.target.value)} placeholder={t("메모")} aria-label={t("메모")} />
                  <div className="flex justify-end"><Button type="submit" size="sm" disabled={busy || !note.trim()}><NotebookPen />{t("메모 추가")}</Button></div>
                </form>
                <ul className="m-0 list-none p-0">{history.map((item, index) => <Activity key={`${item.at}-${index}`} item={item} />)}</ul>
              </TabsContent>

              <TabsContent value="alerts">
                {alerts.length === 0 ? <EmptyState>{t("이 경고 메모에는 실행경고가 없습니다.")}</EmptyState> : (
                  <div className="overflow-hidden rounded-lg border border-border">
                    <Table className="w-full min-w-[640px] text-sm">
                      <TableHeader className="bg-muted/60">
                        <TableRow>
                          <TableHead>{t("심각도")}</TableHead>
                          <TableHead>{t("실행경고")}</TableHead>
                          <TableHead>Run</TableHead>
                          <TableHead>{t("상태")}</TableHead>
                          <TableHead className="w-12"><span className="sr-only">{t("처리")}</span></TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {alerts.map((alert: Alert) => (
                          <TableRow key={alert.id} tabIndex={0} className="cursor-pointer" onClick={() => setOpenId(alert.id)} onKeyDown={(key) => { if (key.key === "Enter") setOpenId(alert.id); }}>
                            <TableCell><SeverityBadge severity={alert.severity} /></TableCell>
                            <TableCell className="max-w-[26rem]"><div className="text-xs font-medium text-muted-foreground">{t(ruleLabel(alert.ruleId))}</div><AlertLine alert={alert} /></TableCell>
                            <TableCell>
                              <div className="min-w-0">
                                <button type="button" className="border-0 bg-transparent p-0 font-mono text-xs text-primary shadow-none hover:underline" onClick={(click) => { click.stopPropagation(); onOpenRun(alert.event.runId); }}>
                                  {shortRunId(alert.event.runId)}#{stepNo(alert.event.seq)}
                                </button>
                                {alert.event.scenario && <div className="truncate text-xs text-muted-foreground">{alert.event.scenario}</div>}
                              </div>
                            </TableCell>
                            <TableCell><Badge tone="info">{t(ALERT_STATUS_LABEL[alert.status])}</Badge></TableCell>
                            <TableCell onClick={(click) => click.stopPropagation()}>
                              <DropdownMenu>
                                <DropdownMenuTrigger asChild><Button type="button" variant="ghost" size="icon" aria-label={t("실행경고 작업")}><MoreHorizontal /></Button></DropdownMenuTrigger>
                                <DropdownMenuContent align="end">
                                  <DropdownMenuItem onSelect={() => setMoving(alert.id)}><ArrowRightLeft />{t("다른 경고 메모로 옮기기")}</DropdownMenuItem>
                                  <DropdownMenuItem onSelect={() => void apply(() => api.removeCaseAlerts(detail.case_id, [alert.id]))}><Trash2 />{t("경고 메모에서 제외")}</DropdownMenuItem>
                                </DropdownMenuContent>
                              </DropdownMenu>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </TabsContent>
            </Tabs>
          </div>

          <Card className="h-fit">
            <CardHeader><CardTitle>{t("정보")}</CardTitle></CardHeader>
            <CardContent>
              <dl className="m-0 grid gap-4">
                <Fact label={t("상태")}><Badge tone={STATUS_TONE[detail.status]}>{t(CASE_STATUS_LABEL[detail.status])}</Badge></Fact>
                <Fact label={t("심각도")}><SeverityBadge severity={detail.severity} /></Fact>
                <Fact label={t("실행경고")}>{alerts.length}</Fact>
                <Fact label={t("만든 사람")}>{detail.created_by}</Fact>
                <Fact label={t("만든 시각")}><Time value={detail.created_at} /></Fact>
                <Fact label={t("갱신")}><Time value={detail.updated_at} /></Fact>
              </dl>
            </CardContent>
          </Card>
        </div>

        <AddToCaseDialog open={moving != null} onOpenChange={(next) => { if (!next) setMoving(null); }} alertIds={moving ? [moving] : []} fromId={detail.case_id} onDone={() => { void load(); window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT)); }} />
        <AlertSheet alert={open} busy={false} onClose={() => setOpenId(null)} onAct={() => undefined} onChanged={() => void load()} onOpenRun={onOpenRun} onOpenCase={onOpenCase} hideCaseOf={detail.case_id} />
      </div>
    </main>
  );
}
