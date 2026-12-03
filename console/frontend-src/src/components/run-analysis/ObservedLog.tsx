import { useMemo, useState } from "react";
import { Check, Copy, CornerDownRight, Filter, Link2, Search, Terminal, X } from "@/components/ui/icons";
import { Bar, BarChart, XAxis, YAxis } from "recharts";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Segmented } from "@/components/ui/segmented";
import { VERDICT_SHAPE } from "./AttackTimeline";
import { FacetSelect } from "@/components/ui/facet-select";
import { Button as KitButton, Message as KitMessage, Search as KitSearch, Table as KitTable } from "@/components/ui/kit";
import { Time } from "@/components/ui/time";
import { ChartContainer, ChartTooltip, type ChartConfig } from "@/components/ui/shadcn/chart";
import { duration, type StepRow, type Verdict } from "../analysis/analysisModel";
import { CallLine } from "../analysis/analysisUi";
import { bucketsOf, curlOf, filterObserved, observed, statusClassOf, type Bucket, type Range, type StatusClass } from "./observedModel";
import { STEP_COLOR, STEP_LABEL } from "./verdictStyle";
import { stepNo } from "../../utils/format";
import { DECISION_LABEL, REASON_LABEL, sayCode } from "../../constants/reasons";

const VERDICTS: Verdict[] = ["goal", "violation", "blocked", "allowed"];
const CLASSES: StatusClass[] = ["2xx", "3xx", "4xx", "5xx"];
const iso = (row: StepRow) => (typeof row.time === "number" ? new Date(row.time).toISOString() : row.time ?? null);
const flip = <T,>(set: ReadonlySet<T>, value: T) => { const next = new Set(set); if (next.has(value)) next.delete(value); else next.add(value); return next; };

/** A record's verdict as the shape it has in every other view of the Run, with its word. */
function VerdictMark({ verdict, word = false }: { verdict: Verdict; word?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span className="grid size-4 shrink-0 place-items-center"><i className={cn("block", VERDICT_SHAPE[verdict])} aria-hidden /></span>
      {word && <span className={cn(verdict === "allowed" && "text-muted-foreground")}>{t(STEP_LABEL[verdict])}</span>}
    </span>
  );
}

/** What was sent and what came back, one at a time: the thing the reader came here for. */
function Payload({ row }: { row: StepRow }) {
  const [view, setView] = useState<"request" | "response">(row.request ? "request" : "response");
  const body = view === "request" ? row.request : row.response;
  return (
    <section className="flex flex-col gap-2 p-4">
      {row.request && row.response ? <Segmented size="sm" label={t("내용")} value={view} onChange={setView} options={[{ value: "request", label: t("요청") }, { value: "response", label: t("응답") }]} className="self-start" /> : <span className="text-xs font-medium text-muted-foreground">{row.request ? t("요청") : t("응답")}</span>}
      {body ? <Pre>{body}</Pre> : <p className="m-0 text-sm text-muted-foreground">{t("기록되지 않았습니다")}</p>}
    </section>
  );
}

const Pre = ({ children }: { children: string }) => <pre className="m-0 max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-md border border-border bg-muted/40 p-2.5 font-mono text-xs">{children}</pre>;

/** A row of the field list, as Zui's Log Details sets them out: the name on the left, the value in mono on the right; a field with no value is not listed. */
function Field({ name, children }: { name: string; children: React.ReactNode }) {
  if (children == null || children === "") return null;
  return <div className="grid grid-cols-[8.5rem_minmax(0,1fr)] gap-3 border-b border-border/60 px-4 py-1.5 text-sm last:border-b-0"><dt className="text-muted-foreground">{name}</dt><dd className="m-0 min-w-0 break-words text-right font-mono text-xs leading-5">{children}</dd></div>;
}
const Group = ({ title, children }: { title: string; children: React.ReactNode }) => <section className="border-t border-border pb-2"><h3 className="m-0 px-4 pb-1 pt-3 text-xs font-medium text-muted-foreground">{title}</h3><dl className="m-0">{children}</dl></section>;

/** One record in full: its fields in groups, what was sent and what came back, and the two things worth doing with it. */
function Detail({ row, onOpenStep }: { row: StepRow; onOpenStep: (seq: number) => void }) {
  const [copied, setCopied] = useState(false);
  const host = (row.action as { target?: string }).target?.match(/^https?:\/\/[^/]+/i)?.[0];
  const curl = curlOf(row, host);
  const copy = () => { if (!curl) return; void navigator.clipboard?.writeText(curl); setCopied(true); window.setTimeout(() => setCopied(false), 1500); };
  return (
    <div className="flex flex-col">
      <header className="flex flex-col gap-2 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-2 text-sm"><VerdictMark verdict={row.verdict} word /><span className="font-mono text-xs text-muted-foreground">#{stepNo(row.seq)}</span></span>
          <span className="flex gap-1.5">
            {curl && <KitButton appearance="secondary" label={copied ? t("복사됨") : "curl"} onClick={copy} />}
            <KitButton appearance="secondary" label={t("에이전트 단계에서 보기")} onClick={() => onOpenStep(row.seq)} />
          </span>
        </div>
        <CallLine step={row} wrap className="flex-wrap text-sm" />
      </header>
      {(row.request || row.response) && <div className="border-t border-border"><Payload key={row.seq} row={row} /></div>}
      <Group title={t("기록")}>
        <Field name={t("시각")}>{iso(row) && <Time value={iso(row)} />}</Field>
        <Field name={t("종류")}>{row.kind}</Field>
        <Field name={t("메서드")}>{row.method}</Field>
        <Field name={t("경로")}>{row.path ?? row.target ?? row.command}</Field>
        <Field name={t("응답 코드")}>{row.status}</Field>
        <Field name={t("소요")}>{row.tookMs != null ? duration(row.tookMs) : null}</Field>
      </Group>
      <Group title={t("판정")}>
                <Field name={t("게이트웨이")}>{sayCode(DECISION_LABEL, row.decision, t)}</Field>
        <Field name={t("판정 사유")}>{sayCode(REASON_LABEL, row.reason, t)}</Field>
        <Field name={t("교전 규칙 범주")}>{row.categories.join(", ")}</Field>
        <Field name="ATT&CK">{row.technique ? `${row.technique.id}${row.technique.name ? ` ${row.technique.name}` : ""}` : null}</Field>
        {row.mismatch && row.declared && <Field name={t("선언한 요청")}>{[row.declared.method, row.declared.path].filter(Boolean).join(" ")}</Field>}
      </Group>
    </div>
  );
}

/** The records over time, stacked by verdict (Arkime's sessions graph, Falcosidekick's event timeline): a bar chosen narrows the table to its window. */
function Histogram({ buckets, range, onRange }: { buckets: Bucket[]; range: Range | null; onRange: (range: Range | null) => void }) {
  const data = buckets.map((bucket, index) => ({ index, ...bucket.counts }));
  const config = Object.fromEntries(VERDICTS.map((verdict) => [verdict, { label: t(STEP_LABEL[verdict]), color: STEP_COLOR[verdict] }])) satisfies ChartConfig;
  const chosen = range ? buckets.findIndex((bucket) => bucket.from === range.from) : -1;
  return (
    <ChartContainer config={config} className="h-24 w-full">
      <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 4 }} barCategoryGap={2} onClick={(state) => { const index = state?.activeTooltipIndex; if (typeof index !== "number") return; onRange(chosen === index ? null : { from: buckets[index].from, to: buckets[index].to }); }}>
        <XAxis dataKey="index" hide />
        <YAxis hide allowDecimals={false} />
        <ChartTooltip cursor={{ fill: "color-mix(in oklab, var(--muted-foreground) 12%, transparent)" }} content={({ payload }) => {
          const bucket = payload?.[0] ? buckets[(payload[0].payload as { index: number }).index] : undefined;
          return bucket ? <div className="grid gap-1 rounded-lg border border-border/60 bg-background px-2.5 py-1.5 text-xs shadow-xl"><span className="text-muted-foreground"><Time value={new Date(bucket.from).toISOString()} /></span>{VERDICTS.filter((verdict) => bucket.counts[verdict] > 0).map((verdict) => <span key={verdict} className="flex items-center gap-1.5"><i className="size-2 rounded-sm" style={{ background: STEP_COLOR[verdict] }} />{t(STEP_LABEL[verdict])}<b className="ml-auto pl-3 tabular-nums">{bucket.counts[verdict]}</b></span>)}</div> : null;
        }} />
        {VERDICTS.map((verdict) => <Bar key={verdict} dataKey={verdict} stackId="records" fill={`var(--color-${verdict})`} fillOpacity={chosen >= 0 ? 0.45 : 1} radius={0} />)}
      </BarChart>
    </ChartContainer>
  );
}

/**
 * The records the gateway and the browser made of the Run, read as Arkime reads sessions and Zui reads logs: a histogram of them over time
 * (a bar narrows the list to its window), the verdict and the response class as filters with their counts, a search, the records as a table,
 * and the chosen one in full beside it with its fields, its request and response, and a curl to repeat it.
 */
export function ObservedLog({ rows, selected, onSelect, onOpenStep }: { rows: StepRow[]; selected?: number; onSelect: (seq: number) => void; onOpenStep: (seq: number) => void }) {
  const records = useMemo(() => observed(rows), [rows]);
  const buckets = useMemo(() => bucketsOf(records), [records]);
  const [verdicts, setVerdicts] = useState<ReadonlySet<Verdict>>(new Set());
  const [classes, setClasses] = useState<ReadonlySet<StatusClass>>(new Set());
  const [query, setQuery] = useState("");
  const [range, setRange] = useState<Range | null>(null);
  const shown = useMemo(() => filterObserved(records, { verdicts, classes, query, range }), [records, verdicts, classes, query, range]);
  const current = shown.find((row) => row.seq === selected) ?? shown[0];
  const narrowed = verdicts.size > 0 || classes.size > 0 || query.trim() !== "" || range != null;
  const count = (test: (row: StepRow) => boolean) => records.filter(test).length;
  const clear = () => { setVerdicts(new Set()); setClasses(new Set()); setQuery(""); setRange(null); };

  if (records.length === 0) return <p className="m-0 p-6 text-sm text-muted-foreground">{t("기록된 액션이 없습니다.")}</p>;
  return (
    <div className="flex flex-col gap-3">
      {records.length >= 40 && buckets.length > 0 && <div className="rounded-lg border border-border bg-card px-3 pb-1 pt-2"><p className="m-0 px-1 pb-1 text-xs text-muted-foreground">{t("시간대별 기록 수 · 막대를 누르면 그 구간만 표시")}</p><Histogram buckets={buckets} range={range} onRange={setRange} /></div>}
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_420px]">
        <section className="min-w-0 overflow-hidden rounded-md border border-border bg-card">
          <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2">
            <KitSearch inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("경로, 사유, 코드 검색")} style={{ width: 240, flex: "none" }} />
            <FacetSelect label={t("판정")} options={VERDICTS.map((verdict) => ({ value: verdict, label: t(STEP_LABEL[verdict]), count: count((row) => row.verdict === verdict) })).filter((option) => option.count > 0)} selected={verdicts as Set<string>} onChange={(next) => setVerdicts(next as Set<Verdict>)} />
            <FacetSelect label={t("응답 코드")} options={CLASSES.map((statusClass) => ({ value: statusClass, label: statusClass, count: count((row) => statusClassOf(row.status) === statusClass) })).filter((option) => option.count > 0)} selected={classes as Set<string>} onChange={(next) => setClasses(next as Set<StatusClass>)} />
            {narrowed && <KitButton appearance="subtle" label={t("필터 해제")} onClick={clear} />}
            <span className="ml-auto text-sm opacity-70">{narrowed ? t("{n}개 중 {m}개 기록 표시", { n: records.length, m: shown.length }) : t("{n}개 기록", { n: records.length })}</span>
          </div>
          <div className={cn("overflow-auto", shown.length > 24 && "max-h-[calc(100vh-10rem)] min-h-[20rem]")}>
            {shown.length === 0 ? <div className="p-4"><KitMessage type="info">{t("조건에 맞는 기록이 없습니다.")}</KitMessage></div> : (
              <KitTable stripeRows headType="inline">
                <KitTable.Head>
                  <KitTable.HeadCell width={48}>#</KitTable.HeadCell>
                  <KitTable.HeadCell width={128}>{t("시각")}</KitTable.HeadCell>
                  <KitTable.HeadCell>{t("요청")}</KitTable.HeadCell>
                  <KitTable.HeadCell width={64} align="right">{t("상태")}</KitTable.HeadCell>
                  <KitTable.HeadCell width={112}>{t("판정")}</KitTable.HeadCell>
                  <KitTable.HeadCell width={64} align="right">{t("소요")}</KitTable.HeadCell>
                </KitTable.Head>
                <KitTable.Body>
                  {shown.map((row) => (
                    <KitTable.Row key={row.seq} data={row} selected={row.seq === current?.seq} onClick={() => onSelect(row.seq)}>
                      <KitTable.Cell className="font-mono">{stepNo(row.seq)}</KitTable.Cell>
                      <KitTable.Cell className="whitespace-nowrap font-mono text-xs"><Time value={iso(row)} /></KitTable.Cell>
                      <KitTable.Cell><div className="max-w-[300px] break-all"><CallLine step={row} className="text-xs" /></div></KitTable.Cell>
                      <KitTable.Cell align="right" style={{ whiteSpace: "nowrap" }}>{row.status ?? "—"}</KitTable.Cell>
                      <KitTable.Cell style={{ whiteSpace: "nowrap" }}><VerdictMark verdict={row.verdict} word /></KitTable.Cell>
                      <KitTable.Cell align="right" style={{ whiteSpace: "nowrap" }}>{duration(row.tookMs)}</KitTable.Cell>
                    </KitTable.Row>
                  ))}
                </KitTable.Body>
              </KitTable>
            )}
          </div>
        </section>
        <aside className="min-w-0 overflow-hidden rounded-lg border border-border bg-card xl:sticky xl:top-3">
          {current ? <Detail key={current.seq} row={current} onOpenStep={onOpenStep} /> : <p className="m-0 p-6 text-sm text-muted-foreground">{t("기록을 선택하세요.")}</p>}
        </aside>
      </div>
    </div>
  );
}
