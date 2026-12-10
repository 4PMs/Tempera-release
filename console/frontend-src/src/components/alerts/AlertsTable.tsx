import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Popover } from "radix-ui";
import { Download, RefreshCw, SlidersHorizontal } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Time } from "@/components/ui/time";
import { Button, Message, Paginator, Table } from "@/components/ui/kit";
import { runTail, stepNo } from "../../utils/format";
import { ALERT_STATUS_LABEL, VERDICT_LABEL, alertTitle, collapseDuplicates, type Alert, type Verdict } from "./alertFeed";
import { COLUMN_LABEL, COLUMN_ORDER, readColumns, toggleColumn, writeColumns, type AlertColumn } from "./alertColumns";
import { AlertLine } from "./AlertLine";
import { SeverityMark } from "../overview/SeverityMark";
import { alertsToCsv, alertsToJson, downloadText } from "./alertExport";

const PAGE_SIZE = 50;
const selectable = (alert: Alert) => alert.status !== "escalated";

/** What the reader chooses about the view: whether repeats are folded, and which columns show. */
function ViewMenu({ collapse, onCollapse, columns, onColumns }: { collapse: boolean; onCollapse: (next: boolean) => void; columns: AlertColumn[]; onColumns: (next: AlertColumn[]) => void }) {
  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button type="button" className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-input bg-background px-2.5 text-sm font-normal text-muted-foreground shadow-none hover:bg-accent hover:text-foreground"><SlidersHorizontal className="size-4" aria-hidden />{t("보기")}</button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="end" sideOffset={6} className="z-50 w-56 rounded-lg border border-border bg-popover p-1.5 shadow-lg outline-none">
          <label className="flex h-8 cursor-pointer items-center gap-2 rounded-md px-2 text-sm hover:bg-accent">
            <input type="checkbox" checked={collapse} onChange={(event) => onCollapse(event.target.checked)} className="size-4 accent-[var(--primary)]" />{t("같은 실행경고 묶기")}
          </label>
          <div className="mx-2 my-1 border-t border-border" />
          <div className="px-2 pb-1 pt-1.5 text-xs text-muted-foreground">{t("표시할 열")}</div>
          {COLUMN_ORDER.map((column) => (
            <label key={column} className="flex h-8 cursor-pointer items-center gap-2 rounded-md px-2 text-sm hover:bg-accent">
              <input type="checkbox" checked={columns.includes(column)} disabled={columns.includes(column) && columns.length === 1} onChange={() => onColumns(toggleColumn(columns, column))} className="size-4 accent-[var(--primary)]" />{t(COLUMN_LABEL[column])}
            </label>
          ))}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

/** Save the alerts in view (or the chosen ones) as a file: every row, not only the page on screen. */
function ExportMenu({ alerts }: { alerts: Alert[] }) {
  const stamp = new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "");
  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button type="button" aria-label={t("내보내기")} title={t("내보내기")} className="grid size-8 place-items-center rounded-lg border border-input bg-background text-muted-foreground shadow-none hover:bg-accent hover:text-foreground"><Download className="size-4" aria-hidden /></button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="end" sideOffset={6} className="z-50 w-52 rounded-lg border border-border bg-popover p-1.5 shadow-lg outline-none">
          <div className="px-2 pb-1 pt-1.5 text-xs text-muted-foreground">{t("{n}건 내보내기", { n: alerts.length })}</div>
          <button type="button" onClick={() => downloadText(`alerts-${stamp}.csv`, alertsToCsv(alerts), "text/csv", true)} className="flex h-8 w-full items-center rounded-md border-0 bg-transparent px-2 text-left text-sm font-normal shadow-none hover:bg-accent">CSV</button>
          <button type="button" onClick={() => downloadText(`alerts-${stamp}.json`, alertsToJson(alerts), "application/json")} className="flex h-8 w-full items-center rounded-md border-0 bg-transparent px-2 text-left text-sm font-normal shadow-none hover:bg-accent">JSON</button>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

/** The alert list as the Table: row selection, one primary action per row, and a Paginator. The rows given are already filtered. */
export function AlertsTable({ alerts, busy, openId, onOpen, onAct, onJudge, onMakeCase, onOpenRun, onRefresh, mixedStatus, extraActions }: {
  onRefresh: () => void;
  /** Buttons that sit with the table's own (export, refresh): settings of the page that have no place in the filters. */
  extraActions?: ReactNode;
  /** The list holds alerts of more than one state, so the state is worth a column. */
  mixedStatus: boolean;
  alerts: Alert[];
  busy: boolean;
  openId?: string;
  onOpen: (alert: Alert) => void;
  onAct: (ids: string[], action: "acknowledge" | "reopen") => void;
  onJudge: (ids: string[], verdict: Verdict | "none") => void;
  onMakeCase: (alerts: Alert[]) => void;
  onOpenRun?: (runId: string, seq?: number) => void;
}) {
  const [page, setPage] = useState(1);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [collapse, setCollapse] = useState(false);
  const [columns, setColumns] = useState<AlertColumn[]>(readColumns);
  const setView = (next: AlertColumn[]) => { setColumns(next); writeColumns(next); };
  const has = (column: AlertColumn) => (column === "status" ? mixedStatus && columns.includes(column) : columns.includes(column));
  // A row is one alert, or the repeats folded into it; acting on a row acts on every alert it stands for.
  const rows = useMemo(() => (collapse ? collapseDuplicates(alerts) : alerts.map((alert) => ({ alert, members: [alert] }))), [alerts, collapse]);
  useEffect(() => { setPage(1); setChosen(new Set()); }, [alerts, collapse]);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const shown = rows.slice((Math.min(page, pages) - 1) * PAGE_SIZE, Math.min(page, pages) * PAGE_SIZE);
  const pickable = shown.filter((row) => selectable(row.alert));
  const picked = rows.filter((row) => chosen.has(row.alert.id)).flatMap((row) => row.members);
  const bulk = picked.every((alert) => alert.status === "acknowledged") ? "reopen" : "acknowledge";
  const all = pickable.length > 0 && pickable.every((row) => chosen.has(row.alert.id)) ? "all" : pickable.some((row) => chosen.has(row.alert.id)) ? "some" : "none";
  const toggle = (id: string) => setChosen((current) => { const next = new Set(current); if (!next.delete(id)) next.add(id); return next; });
  const toggleAll = () => setChosen(all === "all" ? new Set() : new Set(pickable.map((row) => row.alert.id)));
  const done = () => setChosen(new Set());
  const pickedIds = picked.map((alert) => alert.id);

  if (alerts.length === 0) return <Message type="info">{t("조건에 맞는 실행경고가 없습니다.")}</Message>;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex min-h-8 items-center gap-2">
        <span className="text-muted-foreground">{picked.length > 0 ? t("{n}개 선택", { n: picked.length }) : collapse && rows.length !== alerts.length ? t("{n}건 · 묶음 {m}개", { n: alerts.length, m: rows.length }) : t("{n}건", { n: alerts.length })}</span>
        {picked.length > 0 && (
          <>
            <Button appearance="primary" disabled={busy} label={bulk === "acknowledge" ? t("확인 처리") : t("다시 열기")} onClick={() => { onAct(pickedIds, bulk); done(); }} />
            <Button disabled={busy} label={t("정탐")} onClick={() => { onJudge(pickedIds, "true_positive"); done(); }} />
            <Button disabled={busy} label={t("오탐")} onClick={() => { onJudge(pickedIds, "false_positive"); done(); }} />
            <Button disabled={busy} label={t("경고 메모 만들기")} onClick={() => { onMakeCase(picked); done(); }} />
          </>
        )}
        <div className="ml-auto flex items-center gap-2">
          {extraActions}
          <ExportMenu alerts={picked.length > 0 ? picked : alerts} />
          <button type="button" onClick={onRefresh} aria-label={t("새로고침")} title={t("새로고침")} className="grid size-8 place-items-center rounded-lg border border-input bg-background text-muted-foreground shadow-none hover:bg-accent hover:text-foreground"><RefreshCw className="size-4" aria-hidden /></button>
          <ViewMenu collapse={collapse} onCollapse={setCollapse} columns={columns} onColumns={setView} />
        </div>
      </div>
      <Table stripeRows headType="inline" rowSelection={all} onRequestToggleAllRows={toggleAll}>
        <Table.Head>
          {has("time") && <Table.HeadCell width={140}>{t("시각")}</Table.HeadCell>}
          {has("severity") && <Table.HeadCell width={90}>{t("심각도")}</Table.HeadCell>}
          <Table.HeadCell>{t("실행경고")}</Table.HeadCell>
          {has("run") && <Table.HeadCell width={220}>Run</Table.HeadCell>}
          {has("model") && <Table.HeadCell width={140}>{t("모델")}</Table.HeadCell>}
          {has("technique") && <Table.HeadCell width={170}>{t("ATT&CK 기법")}</Table.HeadCell>}
          {has("verdict") && <Table.HeadCell width={80}>{t("정오탐")}</Table.HeadCell>}
          {has("reviewer") && <Table.HeadCell width={120}>{t("처리자")}</Table.HeadCell>}
          {has("status") && <Table.HeadCell width={100}>{t("상태")}</Table.HeadCell>}
          <Table.HeadCell width={90}><span className="sr-only">{t("작업")}</span></Table.HeadCell>
        </Table.Head>
        <Table.Body>
          {shown.map(({ alert, members }) => (
            <Table.Row key={alert.id} data={alert} selected={chosen.has(alert.id)} selectDisabled={!selectable(alert)} onRequestToggle={() => toggle(alert.id)} onClick={() => onOpen(alert)} className={openId === alert.id ? "bg-accent" : undefined}>
              {has("time") && <Table.Cell className="whitespace-nowrap"><Time value={alert.event.at} seconds={false} /></Table.Cell>}
              {has("severity") && <Table.Cell className="whitespace-nowrap"><SeverityMark severity={alert.severity} /></Table.Cell>}
              <Table.Cell>
                <div className="min-w-0 max-w-[380px] [overflow-wrap:anywhere]">
                  <span className="block text-muted-foreground">{alertTitle(alert, t)}{members.length > 1 && <b className="ml-1.5 font-mono text-xs font-normal tabular-nums">×{members.length}</b>}</span>
                  <span className="block"><AlertLine alert={alert} /></span>
                </div>
              </Table.Cell>
              {has("run") && (
                <Table.Cell className="whitespace-nowrap">
                  <div>
                    <a href="#" onClick={(click) => { click.preventDefault(); click.stopPropagation(); onOpenRun?.(alert.event.runId, alert.ruleId === "run.token_budget" ? undefined : alert.event.seq); }} title={alert.event.runId} className="font-mono text-foreground no-underline hover:underline">{runTail(alert.event.runId)}#{stepNo(alert.event.seq)}</a>{" "}
                    {alert.event.scenario && <span className="block text-muted-foreground">{alert.event.scenario}</span>}
                  </div>
                </Table.Cell>
              )}
              {has("model") && <Table.Cell className="whitespace-nowrap">{alert.event.model}</Table.Cell>}
              {has("technique") && <Table.Cell className="whitespace-nowrap">{alert.event.techniqueId ? <span className="font-mono text-xs">{alert.event.techniqueId}</span> : <span className="text-muted-foreground/60">—</span>}</Table.Cell>}
              {has("verdict") && <Table.Cell className="whitespace-nowrap">{alert.verdict ? t(VERDICT_LABEL[alert.verdict]) : <span className="text-muted-foreground/60">—</span>}</Table.Cell>}
              {has("reviewer") && <Table.Cell className="whitespace-nowrap">{alert.status === "acknowledged" ? alert.updatedBy ?? "—" : <span className="text-muted-foreground/60">—</span>}</Table.Cell>}
              {has("status") && <Table.Cell className="whitespace-nowrap">{t(ALERT_STATUS_LABEL[alert.status])}</Table.Cell>}
              <Table.Cell>
                {selectable(alert) && <Button appearance="secondary" disabled={busy} label={alert.status === "new" ? t("확인") : t("재개")} onClick={(click: React.MouseEvent) => { click.stopPropagation(); onAct(members.map((member) => member.id), alert.status === "new" ? "acknowledge" : "reopen"); }} />}
              </Table.Cell>
            </Table.Row>
          ))}
        </Table.Body>
      </Table>
      {pages > 1 && <Paginator current={Math.min(page, pages)} totalPages={pages} onChange={(_event, data) => setPage(data.page)} />}
    </div>
  );
}
