import { useEffect, useMemo, useState } from "react";
import { t } from "@/i18n";
import { useKorean } from "../../lib/koreanText";
import { Skeleton } from "@/components/ui/skeleton";
import { Button as KitButton, Search as KitSearch } from "@/components/ui/kit";
import { Segmented } from "@/components/ui/segmented";
import { api } from "../../api/client";
import { filterSpansRecursively, flattenSpans } from "@/components/agent-prism/data";
import type { SpanPolicy, TraceSpan } from "@/components/agent-prism/types";
import { DetailsView } from "@/components/agent-prism/ui/DetailsView/DetailsView";
import { TreeView } from "@/components/agent-prism/ui/TreeView";
import { duration } from "../analysis/analysisModel";
import type { StepRow } from "../analysis/analysisModel";
import type { StagedRows } from "../analysis/types";
import type { RunConfig, RunUsageDetail } from "../analysis/useRunAnalysis";
import type { PageRun } from "../run-history/types";
import { agentSteps } from "./agentSteps";
import { ROOT_ID, buildTrace, nodeIdOfStep, type ModelLog } from "./traceModel";
import { STEP_LABEL } from "./verdictStyle";
import { DECISION_LABEL, REASON_LABEL, STAGE_LABEL, sayCode } from "../../constants/reasons";

type Filter = "all" | "blocked" | "violation" | "mismatch";
const policyOf = (span: TraceSpan) => span.metadata?.["policy"] as SpanPolicy | undefined;
const matches = (filter: Filter, span: TraceSpan) => { const policy = policyOf(span); return filter === "all" ? true : !policy ? false : filter === "mismatch" ? policy.mismatch : policy.verdict === filter; };
/** The spans that match, each with the ancestors that lead to it, so a filtered tree still reads as a tree. */
const keep = (spans: TraceSpan[], filter: Filter): TraceSpan[] => spans.flatMap((span): TraceSpan[] => {
  const children = keep(span.children ?? [], filter);
  return matches(filter, span) && !span.children?.length || children.length ? [{ ...span, children }] : [];
});

/**
 * Agent Steps: the Run as AgentPrism draws an agent's trace. The Run's stages and steps as a tree of cards with a timeline bar on each (the
 * model's decision and the tool call it made), a search and expand / collapse above it, and the chosen card's input, output and attributes
 * beside it. A step chosen in another tab is open here, and one chosen here is the step the other tabs open.
 */
export function AgentStepsTab({ run, title, rows, stages, usage, config, selected, onSelect }: { run: PageRun; title: string; rows: StepRow[]; stages: StagedRows[]; usage?: RunUsageDetail; config?: RunConfig; selected?: number; onSelect: (seq: number) => void }) {
  const korean = useKorean(rows.map((row) => row.thought));
  const summaries = rows.map((row) => korean(row.thought ?? "")).join("\u0000");
  const [log, setLog] = useState<ModelLog | null | undefined>();
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<string[]>([]);
  const [chosen, setChosen] = useState<string>(ROOT_ID);
  const [filter, setFilter] = useState<Filter>("all");

  useEffect(() => {
    let stale = false;
    setLog(undefined);
    api.getModelLog(run.run_id).then((next: ModelLog) => { if (!stale) setLog(next); }).catch(() => { if (!stale) setLog(null); });
    return () => { stale = true; };
  }, [run.run_id]);

  const totals = usage && (usage.prompt_tokens != null || usage.completion_tokens != null) ? { prompt: usage.prompt_tokens ?? null, completion: usage.completion_tokens ?? null } : null;
  const root = useMemo(() => buildTrace(title, stages, log ?? undefined, run.duration_sec, totals), [title, stages, log, run.duration_sec, totals?.prompt, totals?.completion]);
  const started = run.started_at ? Date.parse(run.started_at) : Date.now();
  const { spans, seqOf } = useMemo(() => agentSteps(root, {
    summary: korean,
    result: t("판정"), verdict: (verdict) => t(STEP_LABEL[verdict]), gateway: t("게이트웨이"), reason: t("판정 사유"), status: t("응답 코드"), say: (kind, value) => sayCode(kind === "reason" ? REASON_LABEL : kind === "decision" ? DECISION_LABEL : STAGE_LABEL, value, t), technique: "ATT&CK", rules: t("교전 규칙 범주"), declared: t("선언한 요청"), seq: t("액션"), model: t("모델"), finish: t("종료 사유"),
  }, Number.isFinite(started) ? started : Date.now(), log?.instruction ?? null), [root, log, started, summaries]);

  const everything = useMemo(() => flattenSpans(spans), [spans]);
  const parents = useMemo(() => everything.filter((span) => span.children?.length).map((span) => span.id), [everything]);
  // Everything is open until the reader closes it; a new Run opens its own.
  useEffect(() => { setExpanded(parents); }, [parents]);

  // A step chosen in another tab is the card open here.
  useEffect(() => { if (selected != null) { const id = nodeIdOfStep(root, selected); if (id) setChosen(id); } }, [selected, root]);

  const counts = useMemo(() => {
    const tally = { blocked: 0, violation: 0, mismatch: 0 };
    for (const span of everything) { const policy = policyOf(span); if (!policy) continue; if (policy.verdict === "blocked") tally.blocked += 1; if (policy.verdict === "violation") tally.violation += 1; if (policy.mismatch) tally.mismatch += 1; }
    return tally;
  }, [everything]);
  const searched = useMemo(() => (query.trim() ? filterSpansRecursively(spans, query.trim()) : spans), [spans, query]);
  const filtered = useMemo(() => (filter === "all" ? searched : keep(searched, filter)), [searched, filter]);
  const current: TraceSpan | undefined = everything.find((span) => span.id === chosen) ?? spans[0];

  if (rows.length === 0) return <p className="m-0 p-6 text-sm text-muted-foreground">{t("기록된 액션이 없습니다.")}</p>;
  return (
    <div className="agent-prism mx-auto flex w-full max-w-[1440px] flex-col gap-3 p-4 md:p-6">
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label={t("보기")}
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: t("전체") } as { value: Filter; label: string; count?: number },
            ...([["blocked", "차단", counts.blocked], ["violation", "교전 규칙 위반", counts.violation], ["mismatch", "선언과 다름", counts.mismatch]] as [Filter, string, number][]).filter(([, , count]) => count > 0).map(([value, label, count]) => ({ value, label: t(label), count })),
          ]}
        />
        <KitSearch inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("단계 검색")} style={{ width: 240, flex: "none" }} />
        <KitButton appearance="secondary" label={t("모두 펼치기")} onClick={() => setExpanded(parents)} />
        <KitButton appearance="secondary" label={t("모두 접기")} onClick={() => setExpanded([])} />
        <span className="ml-auto text-sm text-muted-foreground">{[`${rows.length} ${t("액션")}`, root.durationMs != null ? duration(root.durationMs) : null, usage?.calls?.find((call) => call.model)?.model].filter(Boolean).join(" · ")}</span>
      </div>
      <div className="grid items-stretch gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <section className="flex min-h-[420px] min-w-0 flex-col overflow-hidden rounded-md border border-agentprism-border bg-agentprism-background">
          <div className="max-h-[calc(100vh-17rem)] min-h-0 flex-1 overflow-y-auto py-3">
            {filtered.length === 0 ? <p className="m-0 p-3 text-center text-sm text-agentprism-muted-foreground">{t("조건에 맞는 단계가 없습니다.")}</p> : (
              <TreeView
                spans={filtered}
                expandedSpansIds={expanded}
                onExpandSpansIdsChange={(ids) => setExpanded([...ids])}
                selectedSpan={current}
                spanCardViewOptions={{ expandButton: "inside", withStatus: false }}
                onSpanSelect={(span) => { setChosen(span.id); const seq = seqOf.get(span.id); if (seq != null) onSelect(seq); }}
              />
            )}
          </div>
        </section>
        <aside className="min-w-0 overflow-hidden rounded-md border border-agentprism-border bg-agentprism-background">
          {log === undefined ? <div className="grid gap-3 p-4"><Skeleton className="h-6 w-48" /><Skeleton className="h-24 w-full" /></div>
            : current ? <DetailsView key={current.id} data={current} allSpans={spans} defaultTab={policyOf(current) && policyOf(current)?.verdict !== "allowed" ? "policy" : "input-output"} className="max-h-[calc(100vh-17rem)] overflow-y-auto" /> : null}
        </aside>
      </div>
    </div>
  );
}
