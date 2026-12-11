import { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { useKorean } from "../../lib/koreanText";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FacetSelect } from "@/components/ui/facet-select";
import { Segmented } from "@/components/ui/segmented";
import { Message, Search as KitSearch, Table as KitTable } from "@/components/ui/kit";
import { CallLine } from "../analysis/analysisUi";
import { duration, type StepRow, type Verdict } from "../analysis/analysisModel";
import type { RunGraph, RunWeaknesses } from "../analysis/useRunAnalysis";
import { targetOf, type EndKind } from "./flowModel";
import { ExplorationAttackGraph } from "./ExplorationAttackGraph";
import { NetworkGraph } from "./NetworkGraph";
import { VERDICT_SHAPE } from "./AttackTimeline";
import { FlowTimeline } from "./FlowTimeline";
import { offsetLabel } from "./killChainModel";
import { STEP_LABEL } from "./verdictStyle";
import { stepNo } from "../../utils/format";
import { DECISION_LABEL, REASON_LABEL, sayCode } from "../../constants/reasons";
import { cweTitle, owaspTitle, techniqueTitle } from "../../constants/securityNames";
import { BAND_LABEL, type ScoreBand } from "../overview/findingsFeed";
import { roeRuleText } from "../alerts/alertFeed";
import { api } from "@/api/client";
import { eventOf, extraFacts, recordsOf, type AgentRecord } from "./stepFacts";

const END_LABEL: Record<EndKind, string> = { goal: "목표 도달", violation: "교전 규칙 위반으로 종료", blocked: "차단으로 종료", stopped: "종료" };
const namesOf = () => ({ agent: t("레드팀 에이전트"), end: { goal: t(END_LABEL.goal), violation: t(END_LABEL.violation), blocked: t(END_LABEL.blocked), stopped: t(END_LABEL.stopped) } });

/** A step's verdict as the shape it has in every other view of the Run, with its word beside it when asked. */
function VerdictMark({ verdict, word = false, className }: { verdict: Verdict; word?: boolean; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap", className)}>
      <span className="grid size-4 shrink-0 place-items-center"><i className={cn("block", VERDICT_SHAPE[verdict])} aria-hidden /></span>
      {word && <span className={cn(verdict === "allowed" && "text-muted-foreground")}>{t(STEP_LABEL[verdict])}</span>}
    </span>
  );
}

/** The weaknesses the Run tied to a step (the step that proved them), by step. */
const byStep = (weaknesses?: RunWeaknesses) => new Map((weaknesses?.weaknesses ?? []).filter((item) => item.step != null).map((item) => [item.step as number, item]));

function StepTable({ rows, weaknesses, selected, onSelect }: { rows: StepRow[]; weaknesses?: RunWeaknesses; selected?: number; onSelect: (seq: number) => void }) {
  const korean = useKorean(rows.map((row) => row.thought));
  const nowrap = { whiteSpace: "nowrap" as const };
  const found = byStep(weaknesses);
  // A column nobody filled says nothing; it comes back as soon as one row has a value.
  const hasTechnique = rows.some((row) => row.technique);
  const hasWeakness = rows.some((row) => found.has(row.seq));
  const hasScore = rows.some((row) => found.get(row.seq)?.score?.value != null);
  return (
    <KitTable stripeRows headType="inline" className="[&_td]:px-2 [&_th]:px-2">
      <KitTable.Head>
        <KitTable.HeadCell width={44}>#</KitTable.HeadCell>
        <KitTable.HeadCell>{t("도구 호출")}</KitTable.HeadCell>
        <KitTable.HeadCell width={52} align="right">{t("상태")}</KitTable.HeadCell>
        <KitTable.HeadCell width={96}>{t("판정")}</KitTable.HeadCell>
        {hasTechnique && <KitTable.HeadCell width={88}>ATT&CK</KitTable.HeadCell>}
        {hasWeakness && <KitTable.HeadCell width={132}>{t("취약점")}</KitTable.HeadCell>}
        {hasScore && <KitTable.HeadCell width={52} align="right">CVSS</KitTable.HeadCell>}
        <KitTable.HeadCell width={64} align="right">{t("소요")}</KitTable.HeadCell>
      </KitTable.Head>
      <KitTable.Body>
        {rows.map((row) => (
          <KitTable.Row key={row.seq} data={row} selected={row.seq === selected} onClick={() => onSelect(row.seq)}>
            <KitTable.Cell className="font-mono" style={{ ...nowrap }}>#{stepNo(row.seq)}</KitTable.Cell>
            <KitTable.Cell><div style={{ minWidth: 150, maxWidth: 250, overflowWrap: "anywhere", wordBreak: "break-all" }}>{row.thought && <span style={{ display: "block", marginBottom: 2 }}>{korean(row.thought)}</span>}<span style={{ display: "block" }}><CallLine step={row} className="flex-wrap text-xs" /></span></div></KitTable.Cell>
            <KitTable.Cell align="right" style={nowrap}>{row.status ?? "—"}</KitTable.Cell>
            <KitTable.Cell style={nowrap}><VerdictMark verdict={row.verdict} word /></KitTable.Cell>
            {hasTechnique && <KitTable.Cell className="whitespace-nowrap" title={row.technique ? techniqueTitle(row.technique.id, row.technique.name) ?? undefined : undefined}>{row.technique ? <span className="font-mono text-xs">{row.technique.id}</span> : <span className="text-muted-foreground/60">—</span>}</KitTable.Cell>}
            {hasWeakness && <KitTable.Cell>
              {(() => {
                const item = found.get(row.seq);
                if (!item) return <span className="text-muted-foreground/60">—</span>;
                const owasp = item.owasp ? item.owasp.id.split(":")[0] : null;
                return (
                  <span className="whitespace-nowrap text-xs" title={[cweTitle(item.id, item.name), item.owasp ? owaspTitle(item.owasp.id, item.owasp.name) : null].filter(Boolean).join(" · ")}>
                    <span className="font-mono font-medium">{item.id}</span>{owasp && <span className="text-muted-foreground"> · {owasp}</span>}
                  </span>
                );
              })()}
            </KitTable.Cell>}
            {hasScore && <KitTable.Cell align="right" className="whitespace-nowrap tabular-nums" title={found.get(row.seq)?.score?.band ? t(BAND_LABEL[found.get(row.seq)?.score?.band as ScoreBand]) : undefined}>{found.get(row.seq)?.score?.value != null ? (found.get(row.seq)?.score?.value as number).toFixed(1) : <span className="text-muted-foreground/60">—</span>}</KitTable.Cell>}
            <KitTable.Cell align="right" style={nowrap}>{duration(row.tookMs)}</KitTable.Cell>
          </KitTable.Row>
        ))}
      </KitTable.Body>
    </KitTable>
  );
}

const Pre = ({ children }: { children: React.ReactNode }) => <pre className="m-0 max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-md border border-border bg-muted/40 p-2.5 font-mono text-xs">{children}</pre>;

/** The request and the response of a step, one at a time. */
function Payload({ row }: { row: StepRow }) {
  const [view, setView] = useState<"request" | "response">(row.request ? "request" : "response");
  if (!row.request && !row.response) return null;
  const body = view === "request" ? row.request : row.response;
  return (
    <div className="flex flex-col gap-2">
      {row.request && row.response ? <Segmented size="sm" label={t("내용")} value={view} onChange={setView} options={[{ value: "request", label: t("요청") }, { value: "response", label: t("응답") }]} className="self-start" /> : <span className="text-xs font-medium text-muted-foreground">{row.request ? t("요청") : t("응답")}</span>}
      {body ? <Pre>{body}</Pre> : <p className="m-0 text-sm text-muted-foreground">{t("기록되지 않았습니다")}</p>}
    </div>
  );
}

/** The chosen step: what it did, how the gateway and the rules judged it, and what came back. */
function StepPanel({ rows, start, weaknesses, selected, onSelect, records }: { records: AgentRecord[]; rows: StepRow[]; start?: string | number; weaknesses?: RunWeaknesses; selected?: number; onSelect: (seq: number) => void }) {
  const korean = useKorean(rows.map((row) => row.thought));
  const index = rows.findIndex((row) => row.seq === selected);
  const row = rows[index];
  if (!row) return <p className="m-0 p-4 text-sm text-muted-foreground">{t("액션을 선택하세요.")}</p>;
  const move = (delta: number) => { const next = rows[index + delta]; if (next) onSelect(next.seq); };
  const item = byStep(weaknesses).get(row.seq);
  const at = offsetLabel(row.time, start);
  const facts: ([string, React.ReactNode] | null)[] = [
    row.status != null ? [t("응답 코드"), <span key="s" className="tabular-nums">{row.status}</span>] : null,
    row.decision ? [t("게이트웨이"), sayCode(DECISION_LABEL, row.decision, t)] : null,
    row.reason ? [t("판정 사유"), sayCode(REASON_LABEL, row.reason, t)] : null,
    row.tookMs != null ? [t("소요"), <span key="d" className="tabular-nums">{duration(row.tookMs)}</span>] : null,
    row.technique ? ["ATT&CK", <span key="t"><span className="font-mono text-xs">{row.technique.id}</span>{techniqueTitle(row.technique.id, row.technique.name) && <span className="ml-1.5 text-muted-foreground">{techniqueTitle(row.technique.id, row.technique.name)}</span>}</span>] : null,
    row.categories.length > 0 ? [t("교전 규칙"), roeRuleText(row.categories, t)] : null,
    row.mismatch && row.declared ? [t("선언한 요청"), <span key="x" className="break-all font-mono text-xs">{[row.declared.method, row.declared.path].filter(Boolean).join(" ")}</span>] : null,
  ];
  const shownFacts = facts.filter((fact): fact is [string, React.ReactNode] => fact != null);
  const extra = extraFacts(eventOf(records, row.seq, row.action.raw_action), row.action.raw_action);
  return (
    <div className="flex flex-col gap-4 p-4">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-sm"><VerdictMark verdict={row.verdict} word /><span className="font-mono text-xs tabular-nums text-muted-foreground">#{stepNo(row.seq)}{at ? ` · ${at}` : ""}</span></span>
        <span className="flex gap-1"><Button type="button" variant="outline" size="icon" className="size-7" aria-label={t("이전 액션")} disabled={index <= 0} onClick={() => move(-1)}><ChevronLeft /></Button><Button type="button" variant="outline" size="icon" className="size-7" aria-label={t("다음 액션")} disabled={index >= rows.length - 1} onClick={() => move(1)}><ChevronRight /></Button></span>
      </div>
      <CallLine step={row} wrap className="flex-wrap text-sm" />
      {row.thought && <p className="m-0 text-sm text-muted-foreground">{korean(row.thought)}</p>}
      {shownFacts.length > 0 && (
        <dl className="m-0 grid grid-cols-[84px_minmax(0,1fr)] gap-x-3 gap-y-2 border-t border-border pt-3 text-sm">
          {shownFacts.map(([label, value]) => <div key={label} className="contents"><dt className="text-xs leading-5 text-muted-foreground">{label}</dt><dd className="m-0 min-w-0">{value}</dd></div>)}
        </dl>
      )}
      {item && (
        <div className="flex flex-col gap-0.5 border-t border-border pt-3 text-sm">
          <span className="flex items-baseline gap-2"><span className="font-mono text-xs font-medium">{item.id}</span><span>{cweTitle(item.id, item.name)}</span></span>
          <span className="text-xs tabular-nums text-muted-foreground">{[item.owasp ? `${item.owasp.id.split(":")[0]} · ${owaspTitle(item.owasp.id, item.owasp.name)}` : null, item.score?.value != null ? `CVSS ${item.score.value.toFixed(1)}${item.score.band ? ` · ${t(BAND_LABEL[item.score.band as ScoreBand])}` : ""}` : null].filter(Boolean).join(" · ")}</span>
        </div>
      )}
      {extra.length > 0 && (
        <div className="flex flex-col gap-2 border-t border-border pt-3">
          <h3 className="m-0 text-sm font-medium">{t("추가 설명")}</h3>
          <dl className="m-0 grid grid-cols-[84px_minmax(0,1fr)] gap-x-3 gap-y-2 text-sm">
            {extra.map(([label, value]) => <div key={label} className="contents"><dt className="text-xs leading-5 text-muted-foreground">{t(label)}</dt><dd className="m-0 min-w-0 whitespace-pre-wrap break-words">{value}</dd></div>)}
          </dl>
        </div>
      )}
      {(row.request || row.response) && <div className="border-t border-border pt-3"><Payload key={row.seq} row={row} /></div>}
    </div>
  );
}

/** The Run as a report reads it: the actions that decided something, in order, and the routine ones between them in one row you can fold. A line down the left runs through the shapes. */
function KeyPath({ rows, start, weaknesses, selected, onSelect }: { rows: StepRow[]; start?: string | number; weaknesses?: RunWeaknesses; selected?: number; onSelect: (seq: number) => void }) {
  // Routine actions are open until the reader folds them; a folded start looks like an empty page.
  const [folded, setFolded] = useState<Set<number>>(new Set());
  const proven = useMemo(() => new Map((weaknesses?.weaknesses ?? []).filter((item) => item.state === "confirmed" && item.step != null).map((item) => [item.step as number, item])), [weaknesses]);
  const acting = rows.filter((row) => row.kind !== "done");
  const items = useMemo(() => {
    const out: ({ key: number; row: StepRow } | { key: number; gap: StepRow[] })[] = [];
    let quiet: StepRow[] = [];
    for (const row of acting) {
      if (row.verdict === "allowed" && !proven.has(row.seq)) { quiet.push(row); continue; }
      if (quiet.length) { out.push({ key: quiet[0].seq, gap: quiet }); quiet = []; }
      out.push({ key: row.seq, row });
    }
    if (quiet.length) out.push({ key: quiet[0].seq, gap: quiet });
    return out;
  }, [acting, proven]);
  const korean = useKorean(rows.map((row) => row.thought));
  const rail = <i className="pointer-events-none absolute inset-y-0 left-[76px] w-px bg-border" aria-hidden />;
  const line = (row: StepRow) => {
    const finding = proven.get(row.seq);
    return (
      <button key={row.seq} type="button" onClick={() => onSelect(row.seq)} aria-pressed={row.seq === selected} className={cn("relative grid w-full grid-cols-[40px_16px_minmax(0,1fr)] items-start gap-x-4 border-0 py-2.5 pl-4 pr-4 text-left shadow-none transition-colors", row.seq === selected ? "bg-accent" : "bg-card hover:bg-accent/50")}>
        {rail}
        <span className="pt-px text-right font-mono text-xs tabular-nums text-muted-foreground">{offsetLabel(row.time, start) ?? ""}</span>
        <span className="relative z-10 grid h-5 place-items-center bg-inherit"><VerdictMark verdict={row.verdict} /></span>
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="flex flex-wrap items-center gap-x-2.5 text-xs text-muted-foreground">
            <span className="font-mono tabular-nums">#{stepNo(row.seq)}</span>
            <span className={cn(row.verdict !== "allowed" && "font-medium text-foreground")}>{t(STEP_LABEL[row.verdict])}</span>
            {row.technique && <span className="font-mono">{row.technique.id}</span>}
            {finding && <span className="font-mono font-medium text-foreground">{finding.id}{finding.score?.value != null ? ` · ${finding.score.value.toFixed(1)}` : ""}</span>}
            <span className="ml-auto tabular-nums">{duration(row.tookMs)}</span>
          </span>
          {row.thought && <span className="line-clamp-2 text-sm">{korean(row.thought)}</span>}
          <CallLine step={row} className={row.thought ? "text-xs text-muted-foreground" : "text-sm"} />
          {row.reason && <span className="line-clamp-2 text-xs text-muted-foreground">{sayCode(REASON_LABEL, row.reason, t)}</span>}
        </span>
      </button>
    );
  };
  return (
    <div className="max-h-[640px] overflow-auto">
      {items.map((item) => "row" in item ? line(item.row) : (
        <div key={`gap-${item.key}`}>
          <button type="button" aria-expanded={!folded.has(item.key)} onClick={() => setFolded((current) => { const next = new Set(current); if (next.has(item.key)) next.delete(item.key); else next.add(item.key); return next; })} className="relative grid w-full grid-cols-[40px_16px_minmax(0,1fr)] items-center gap-x-4 border-0 bg-card py-1.5 pl-4 pr-4 text-left text-xs text-muted-foreground shadow-none transition-colors hover:bg-accent/50">
            {rail}
            <span className="text-right font-mono tabular-nums">{offsetLabel(item.gap[0].time, start) ?? ""}</span>
            <span className="relative z-10 grid h-4 place-items-center bg-inherit"><i className="block size-1 rounded-full bg-border" aria-hidden /></span>
            <span>{t("{n}개 일반 액션", { n: item.gap.length })} · #{stepNo(item.gap[0].seq)}{item.gap.length > 1 ? `–${stepNo(item.gap[item.gap.length - 1].seq)}` : ""}</span>
          </button>
          {!folded.has(item.key) && item.gap.map(line)}
        </div>
      ))}
    </div>
  );
}

/**
 * Attack Flow: the Run's key path first (what decided something, in order), with the whole graph, the table and the timeline one switch away.
 * The verdict chips and the search narrow every view alike; the chosen action is shown in full on the right.
 */
export function AttackFlowTab({ runId, rows, weaknesses, graph, selected, onSelect }: { runId: string; rows: StepRow[]; weaknesses?: RunWeaknesses; graph?: RunGraph; selected?: number; onSelect: (seq: number) => void }) {
  // What the agent said about each action; read once per Run, and the panel shows nothing extra where it has no record.
  const [records, setRecords] = useState<AgentRecord[]>([]);
  useEffect(() => {
    let current = true;
    setRecords([]);
    api.getAgentRecords(runId).then((body) => { if (current) setRecords(recordsOf(body)); }).catch(() => undefined);
    return () => { current = false; };
  }, [runId]);
  const names = useMemo(namesOf, []);
  const [view, setView] = useState<"path" | "explore" | "graph" | "timeline">("path");
  // The key path and the full table are one list: the table is the same actions with every column, not a separate view.
  const [detail, setDetail] = useState<"summary" | "detail">("summary");
  const [query, setQuery] = useState("");
  const [only, setOnly] = useState<Set<string>>(new Set());

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return rows.filter((row) => (only.size === 0 || only.has(row.verdict)) && (!needle || `${row.method ?? ""} ${row.path ?? ""} ${row.target ?? ""} ${row.command ?? ""} ${row.thought ?? ""}`.toLowerCase().includes(needle)));
  }, [rows, query, only]);
  if (rows.length === 0) return <p className="m-0 p-6 text-sm text-muted-foreground">{t("기록된 액션이 없습니다.")}</p>;
  const current = selected ?? rows.find((row) => row.verdict === "goal" || row.verdict === "violation")?.seq ?? rows[0].seq;
  const narrowed = only.size > 0 || query.trim() !== "";
  const points = new Set(filtered.filter((row) => row.kind !== "done").map((row) => targetOf(row))).size;

  const verdictOptions = (["goal", "violation", "blocked", "allowed"] as Verdict[]).map((verdict) => ({ value: verdict, label: t(STEP_LABEL[verdict]), count: rows.filter((row) => row.verdict === verdict).length })).filter((option) => option.count > 0);

  const start = rows.find((row) => row.time != null)?.time;
  const views: { value: typeof view; label: string }[] = [{ value: "path", label: t("핵심 경로") }, { value: "timeline", label: t("타임라인") }, { value: "explore", label: t("공격 그래프") }, { value: "graph", label: t("네트워크") }];

  return (
    <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-3 p-4 md:p-6">
      <div className="flex flex-wrap items-center gap-2">
        <Segmented label={t("보기")} value={view} onChange={setView} options={views} />
        {view === "path" && <Segmented size="sm" label={t("자세히")} value={detail} onChange={setDetail} options={[{ value: "summary", label: t("요약") }, { value: "detail", label: t("상세 표") }]} />}
        <KitSearch inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("액션 검색")} style={{ width: 240, flex: "none" }} />
        <FacetSelect label={t("판정")} options={verdictOptions} selected={only} onChange={setOnly} />
        <span className="ml-auto text-sm text-muted-foreground">{narrowed ? `${t("{n}개 중 {m}개 액션 표시", { n: rows.length, m: filtered.length })} · ` : ""}{t("{n}개 액션 · {m}개 지점", { n: filtered.filter((row) => row.kind !== "done").length, m: points })}</span>
      </div>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
        <section className="min-w-0 overflow-hidden rounded-lg border border-border bg-card">
          {filtered.length === 0 ? <div className="p-4"><Message type="info">{t("조건에 맞는 액션이 없습니다.")}</Message></div>
            : view === "path" && detail === "detail" ? <div className="max-h-[640px] overflow-auto"><StepTable rows={filtered} weaknesses={weaknesses} selected={current} onSelect={onSelect} /></div>
            : view === "path" ? <KeyPath rows={filtered} start={start} weaknesses={weaknesses} selected={current} onSelect={onSelect} />
            : view === "timeline" ? <FlowTimeline rows={filtered} selected={current} onSelect={onSelect} />
            : view === "explore" ? <ExplorationAttackGraph rows={filtered} weaknesses={weaknesses} graph={graph} selected={current} onSelect={onSelect} />
            : <NetworkGraph rows={filtered} weaknesses={weaknesses} selected={current} onSelect={onSelect} names={names} />}
        </section>
        <aside className="rounded-lg border border-border bg-card xl:sticky xl:top-3"><StepPanel records={records} rows={rows} start={start} weaknesses={weaknesses} selected={current} onSelect={onSelect} /></aside>
      </div>
    </div>
  );
}
