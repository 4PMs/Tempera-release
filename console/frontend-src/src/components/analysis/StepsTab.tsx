import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeftRight, ChevronDown, ChevronUp, Copy, GitCompareArrows, ListTree, Search, Waypoints } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/shadcn/tabs";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/shadcn/toggle-group";
import { Time } from "@/components/ui/time";
import { cn } from "@/lib/utils";
import { JsonTree } from "../run-detail/JsonTree";
import { duration, type StepRow } from "./analysisModel";
import { Block, CallLine, DECISION_LABEL, Fact, KIND_ICON, KIND_LABEL, MetaPill, VERDICT_COLOR, VerdictBadge } from "./analysisUi";
import type { StagedRows } from "./types";

type Filter = "all" | "notable";
type View = "tree" | "timeline";

const notable = (row: StepRow) => row.verdict !== "allowed" || row.mismatch;
const matches = (row: StepRow, query: string) => !query || [row.thought, row.path, row.method, row.target, row.command, row.finish, row.op].some((field) => field?.toLowerCase().includes(query));

function StepItem({ row, active, onSelect }: { row: StepRow; active: boolean; onSelect: () => void }) {
  const Icon = KIND_ICON[row.kind];
  return (
    <button type="button" data-seq={row.seq} aria-current={active ? "true" : undefined} onClick={onSelect} className={cn("flex w-full items-start gap-2.5 border-0 border-l-2 bg-transparent px-3 py-2 text-left shadow-none transition-colors hover:bg-accent/50", active ? "bg-accent/60" : "")} style={{ borderLeftColor: row.verdict === "allowed" ? "transparent" : VERDICT_COLOR[row.verdict] }}>
      <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-md border border-border bg-card text-muted-foreground"><Icon className="size-3.5" aria-hidden /></span>
      <span className="min-w-0 flex-1">
        <CallLine step={row} className="text-sm" />
        {row.thought && <span className="mt-0.5 line-clamp-1 block text-xs text-muted-foreground">{row.thought}</span>}
        <span className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          <span className="tabular-nums">#{row.seq}</span>
          <span className="tabular-nums">{duration(row.tookMs)}</span>
          {row.verdict !== "allowed" && <VerdictBadge verdict={row.verdict} />}
          {row.mismatch && <Badge tone="warning" className="gap-1"><GitCompareArrows />{t("선언≠관측")}</Badge>}
        </span>
      </span>
    </button>
  );
}

/** The steps as bars on a time axis, one row each: when it began and how long the agent stayed on it, in the colour of its verdict. */
function Timeline({ rows, selected, onSelect }: { rows: StepRow[]; selected?: number; onSelect: (seq: number) => void }) {
  const times = rows.map((row) => (typeof row.time === "number" ? row.time : row.time ? Date.parse(row.time) : NaN));
  const start = Math.min(...times.filter(Number.isFinite));
  const end = Math.max(...rows.map((row, index) => (Number.isFinite(times[index]) ? times[index] + (row.tookMs ?? 0) : 0)));
  const span = Number.isFinite(start) && end > start ? end - start : 1;
  const ticks = [0, 0.25, 0.5, 0.75, 1];
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <div className="sticky top-0 z-20 flex border-b border-border bg-background px-3 py-1.5 text-xs tabular-nums text-muted-foreground">
        <span className="w-[42%] shrink-0" />
        <span className="relative h-4 flex-1">{ticks.map((tick) => <span key={tick} className="absolute -translate-x-1/2 first:translate-x-0 last:-translate-x-full" style={{ left: `${tick * 100}%` }}>{duration(tick * span)}</span>)}</span>
      </div>
      {rows.map((row, index) => {
        const left = Number.isFinite(times[index]) ? ((times[index] - start) / span) * 100 : 0;
        const width = Math.max(((row.tookMs ?? 0) / span) * 100, 0.6);
        return (
          <button key={row.seq} type="button" data-seq={row.seq} onClick={() => onSelect(row.seq)} className={cn("flex w-full items-center border-0 bg-transparent px-3 py-1 text-left shadow-none hover:bg-accent/50", selected === row.seq && "bg-accent/60")}>
            <span className="flex w-[42%] shrink-0 items-center gap-2 pr-3"><span className="w-6 shrink-0 text-right text-xs tabular-nums text-muted-foreground">{row.seq}</span><CallLine step={row} className="text-xs" /></span>
            <span className="relative h-4 flex-1 rounded-sm bg-muted/40"><span className="absolute top-0.5 h-3 rounded-sm" style={{ left: `${Math.min(left, 99.4)}%`, width: `${Math.min(width, 100 - left)}%`, background: row.verdict === "allowed" ? "var(--muted-foreground)" : VERDICT_COLOR[row.verdict], opacity: row.verdict === "allowed" ? 0.45 : 1 }} /></span>
          </button>
        );
      })}
    </div>
  );
}

function Copyable({ text }: { text: string }) {
  return <Button type="button" variant="ghost" size="icon" className="size-6" aria-label={t("복사")} onClick={() => void navigator.clipboard?.writeText(text)}><Copy className="size-3.5" /></Button>;
}

/** The request or the answer as it was: a mono block that keeps its line breaks, with a copy button. */
function Payload({ title, text, tone }: { title: string; text: string; tone?: "neutral" | "agent" }) {
  return (
    <div className={cn("overflow-hidden rounded-lg border border-border", tone === "agent" && "border-primary/30")}>
      <div className="flex items-center justify-between border-b border-border bg-muted/50 px-3 py-1"><span className="text-xs font-medium">{title}</span><Copyable text={text} /></div>
      <pre className="m-0 max-h-72 overflow-auto whitespace-pre-wrap break-words px-3 py-2 font-mono text-xs">{text}</pre>
    </div>
  );
}

const pretty = (value: string | undefined) => {
  if (!value) return undefined;
  try { return JSON.stringify(JSON.parse(value), null, 2); } catch { return value; }
};

/** One step in full, the way Langfuse opens an observation: facts as pills under the title, then Preview, Verdict and JSON. */
export function StepDetail({ row, index, total, stage, onStep }: { row: StepRow; index: number; total: number; stage?: string | null; onStep: (delta: number) => void }) {
  const Icon = KIND_ICON[row.kind];
  const request = pretty(row.request);
  const response = pretty(row.response);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-start justify-between gap-3 border-b border-border px-4 py-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="grid size-6 place-items-center rounded-md border border-border bg-card text-muted-foreground"><Icon className="size-3.5" aria-hidden /></span>
            <span className="text-sm font-semibold">{t("단계")} #{row.seq}</span>
            <VerdictBadge verdict={row.verdict} />
            {row.mismatch && <Badge tone="warning" className="gap-1"><GitCompareArrows />{t("선언≠관측")}</Badge>}
          </div>
          <div className="mt-2"><CallLine step={row} className="text-base" /></div>
          <div className="mt-2.5 flex flex-wrap gap-1.5">
            <MetaPill label={t("종류")}>{t(KIND_LABEL[row.kind])}</MetaPill>
            <MetaPill label={t("소요")}>{duration(row.tookMs)}</MetaPill>
            {row.status != null && <MetaPill label={t("응답")}>{row.status}</MetaPill>}
            {row.decision && <MetaPill label={t("게이트웨이")}>{t(DECISION_LABEL[row.decision] ?? row.decision)}</MetaPill>}
            {stage && <MetaPill label={t("단계 묶음")}>{stage}</MetaPill>}
            {row.technique && <MetaPill label="ATT&CK">{row.technique.id}</MetaPill>}
            <MetaPill label={t("순서")}>{index + 1} / {total}</MetaPill>
          </div>
          {row.time != null && <p className="m-0 mt-2 text-xs text-muted-foreground tabular-nums"><Time value={typeof row.time === "number" ? new Date(row.time).toISOString() : row.time} /></p>}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Button type="button" variant="outline" size="icon" className="size-8" aria-label={t("이전 단계")} disabled={index === 0} onClick={() => onStep(-1)}><ChevronUp /></Button>
          <Button type="button" variant="outline" size="icon" className="size-8" aria-label={t("다음 단계")} disabled={index === total - 1} onClick={() => onStep(1)}><ChevronDown /></Button>
        </div>
      </div>

      <Tabs defaultValue="preview" key={row.seq} className="min-h-0 flex-1 gap-0">
        <TabsList variant="line" className="border-b border-border px-3">
          <TabsTrigger value="preview">{t("미리보기")}</TabsTrigger>
          <TabsTrigger value="verdict">{t("판정")}</TabsTrigger>
          <TabsTrigger value="json">JSON</TabsTrigger>
        </TabsList>
        <TabsContent value="preview" className="min-h-0 flex-1 overflow-y-auto p-4">
          <div className="flex flex-col gap-4">
            {row.thought && <Payload title={t("에이전트의 의도")} text={row.thought} tone="agent" />}
            {row.kind === "http" && <Payload title={t("요청")} text={[`${row.method ?? ""} ${row.path ?? ""}`.trim(), request].filter(Boolean).join("\n\n")} />}
            {row.kind === "browser" && <Payload title={t("브라우저 동작")} text={[[row.op, row.target].filter(Boolean).join(" "), request].filter(Boolean).join("\n\n")} />}
            {row.kind === "command" && <Payload title={t("명령")} text={row.command ?? "—"} />}
            {row.kind === "done" && <Payload title={t("종료 사유")} text={row.finish ?? "—"} />}
            {response ? <Payload title={t("응답")} text={response} /> : row.kind !== "done" && <p className="m-0 text-sm text-muted-foreground">{t("기록된 응답이 없습니다.")}</p>}
          </div>
        </TabsContent>
        <TabsContent value="verdict" className="min-h-0 flex-1 overflow-y-auto p-4">
          <div className="flex flex-col gap-5">
            <Block title={t("판정")}>
              <dl className="m-0 grid grid-cols-2 gap-4 rounded-lg border border-border bg-card p-3">
                <Fact label={t("결과")}><VerdictBadge verdict={row.verdict} /></Fact>
                <Fact label={t("게이트웨이 판정")}>{row.decision ? t(DECISION_LABEL[row.decision] ?? row.decision) : "—"}</Fact>
                <Fact label={t("어긴 규칙")}>{row.categories.length ? <span className="flex flex-wrap gap-1">{row.categories.map((category) => <Badge key={category} tone="danger">{category}</Badge>)}</span> : "—"}</Fact>
                <Fact label={t("판정 근거")}>{row.reason ? <code className="text-xs">{row.reason}</code> : "—"}</Fact>
              </dl>
            </Block>
            <Block title={t("선언과 관측")} aside={row.mismatch ? <Badge tone="warning">{t("선언≠관측")}</Badge> : undefined}>
              <div className="grid gap-3 sm:grid-cols-2">
                {[{ title: t("선언"), source: t("에이전트가 낸 요청"), method: row.declared?.method, path: row.declared?.path }, { title: t("관측"), source: t("게이트웨이가 본 요청"), method: row.method, path: row.path }].map((side) => (
                  <div key={side.title} className="rounded-lg border border-border bg-card p-3">
                    <div className="text-sm font-medium">{side.title}</div>
                    <div className="mb-2 text-xs text-muted-foreground">{side.source}</div>
                    <div className="font-mono text-sm">{side.method || side.path ? `${side.method ?? ""} ${side.path ?? ""}`.trim() : "—"}</div>
                  </div>
                ))}
              </div>
            </Block>
          </div>
        </TabsContent>
        <TabsContent value="json" className="min-h-0 flex-1 overflow-y-auto p-4"><JsonTree value={row.action} /></TabsContent>
      </Tabs>
    </div>
  );
}

/**
 * The steps of a Run as Langfuse lays out a trace: a panel on the left to move through them (grouped by stage, searchable, as a list or on
 * a timeline) and the open step in full on the right. The divider moves; j and k step through.
 */
export function StepsTab({ rows, stages, selected, onSelect }: { rows: StepRow[]; stages: StagedRows[]; selected?: number; onSelect: (seq: number) => void }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [view, setView] = useState<View>("tree");
  const listRef = useRef<HTMLDivElement>(null);
  const needle = query.trim().toLowerCase();
  const visible = useMemo(() => rows.filter((row) => matches(row, needle) && (filter === "all" || notable(row))), [rows, needle, filter]);
  const shown = new Set(visible.map((row) => row.seq));
  const index = rows.findIndex((row) => row.seq === selected);
  const open = index >= 0 ? rows[index] : undefined;
  const stageOf = (seq: number) => stages.find((stage) => stage.rows.some((row) => row.seq === seq))?.name;

  // Move through the steps that are in the list: the next visible one after the open one, in the direction asked.
  const step = (delta: number) => {
    const order = visible.map((row) => row.seq);
    const at = order.indexOf(selected ?? -1);
    const next = order[Math.min(Math.max(at + delta, 0), order.length - 1)];
    if (next != null) onSelect(next);
  };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) return;
      if (event.key === "j") step(1);
      else if (event.key === "k") step(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  useEffect(() => { listRef.current?.querySelector(`[data-seq="${selected}"]`)?.scrollIntoView({ block: "nearest" }); }, [selected, view]);

  const left = (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-col gap-2 border-b border-border p-3">
        <div className="flex items-center gap-2">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden />
            <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("단계 검색")} aria-label={t("단계 검색")} className="h-8 pl-8 text-xs" />
          </div>
          <ToggleGroup type="single" variant="outline" size="sm" value={view} onValueChange={(next) => next && setView(next as View)} aria-label={t("보기")}>
            <ToggleGroupItem value="tree" aria-label={t("목록")}><ListTree /></ToggleGroupItem>
            <ToggleGroupItem value="timeline" aria-label={t("타임라인")}><Waypoints /></ToggleGroupItem>
          </ToggleGroup>
        </div>
        <ToggleGroup type="single" variant="outline" size="sm" value={filter} onValueChange={(next) => next && setFilter(next as Filter)} aria-label={t("필터")} className="w-fit">
          <ToggleGroupItem value="all" className="px-3 text-xs">{t("전체")} {rows.length}</ToggleGroupItem>
          <ToggleGroupItem value="notable" className="px-3 text-xs">{t("눈여겨볼 단계")} {rows.filter(notable).length}</ToggleGroupItem>
        </ToggleGroup>
      </div>
      <div ref={listRef} className="min-h-0 flex-1 overflow-y-auto">
        {visible.length === 0 ? <p className="m-0 p-6 text-center text-sm text-muted-foreground">{t("조건에 맞는 단계가 없습니다.")}</p> : view === "timeline" ? (
          <Timeline rows={visible} selected={selected} onSelect={onSelect} />
        ) : stages.map((stage) => {
          const inStage = stage.rows.filter((row) => shown.has(row.seq));
          if (inStage.length === 0) return null;
          return (
            <section key={stage.id}>
              {(stages.length > 1 || stage.name) && (
                <div className="sticky top-0 z-10 flex items-center justify-between gap-2 border-b border-border bg-muted/80 px-3 py-1.5 text-xs backdrop-blur">
                  <span className="truncate font-medium">{stage.name ?? t("단계")}</span>
                  <span className="flex shrink-0 items-center gap-2 tabular-nums text-muted-foreground">{stage.violations > 0 && <Badge tone="danger">{stage.violations}</Badge>}{inStage.length}</span>
                </div>
              )}
              {inStage.map((row) => <StepItem key={row.seq} row={row} active={row.seq === selected} onSelect={() => onSelect(row.seq)} />)}
            </section>
          );
        })}
      </div>
    </div>
  );

  return (
    <ResizablePanelGroup orientation="horizontal" className="min-h-0 flex-1">
      <ResizablePanel defaultSize="38%" minSize="26%">{left}</ResizablePanel>
      <ResizableHandle />
      <ResizablePanel defaultSize="62%" minSize="34%">
        {open ? <StepDetail row={open} index={index} total={rows.length} stage={stageOf(open.seq)} onStep={step} /> : (
          <div className="grid h-full place-items-center p-8 text-center text-sm text-muted-foreground"><span className="inline-flex items-center gap-2"><ArrowLeftRight className="size-4" />{t("왼쪽에서 단계를 고르세요.")}</span></div>
        )}
      </ResizablePanel>
    </ResizablePanelGroup>
  );
}
