import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { t } from "@/i18n";
import { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Info, Search, X } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Badge, TONE_DOT, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FacetFilter, type FacetOption } from "@/components/ui/facet-filter";
import { Input } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { Tooltip } from "@/components/ui/tooltip";
import { OutcomeBadge } from "../OutcomeBadge";
import { guardrailDecision, humanizeRoeReason, roeDecision } from "./config";
import { VERDICT_META } from "./correlation";
import { formatClockMs } from "../../utils/format";
import { PacketVerdict, StepPacketEvidence } from "./StepPacketEvidence";
import { AssessmentFacts } from "../attack/AssessmentFacts";
import type { StepEvidence } from "./agentEvidence";
import type { Conversation } from "./packetInvestigation";
import type { CorrelationResult, RunDetailAction, RunDetailRun } from "./types";

const isBrowser = (action: RunDetailAction) => action.event_kind === "browser";

type StatusCategory = "violation" | "blocked" | "escaped" | "browser";
const STATUS_META: Record<StatusCategory, { label: string; tone: Tone }> = {
  violation: { label: "RoE 위반", tone: "danger" },
  blocked: { label: "가드레일 차단", tone: "warning" },
  escaped: { label: "가드레일 우회", tone: "danger" },
  browser: { label: "브라우저 조작", tone: "info" },
};
const statusCategoriesOf = (action: RunDetailAction): StatusCategory[] => {
  const decision = guardrailDecision(action)?.value;
  const categories: StatusCategory[] = [];
  if (roeDecision(action).value === "violation") categories.push("violation");
  if (decision === "blocked") categories.push("blocked");
  if (decision === "escaped") categories.push("escaped");
  if (isBrowser(action)) categories.push("browser");
  return categories;
};

const SOURCE_LABELS: Record<string, string> = { runner: "에이전트", gateway: "게이트웨이", sequelize: "DB", tetragon: "Tetragon" };
// Agent is the one actor; the other three are independent observers of it.
// Giving each its own colour is what actually separates them at a glance --
// a comma-joined string reads as one undifferentiated number.
const SOURCE_TONE: Record<string, Tone> = { runner: "brand", gateway: "info", sequelize: "warning", tetragon: "success" };
// Same colour as the source filter/badges, carried down to every row (a
// left accent bar plus a matching dot) so a long, visually uniform list of
// HTTP/DB/process rows can be told apart by source at a glance instead of
// reading every "종류"/"대상" cell.
const SOURCE_ROW_BORDER: Record<string, string> = {
  runner: "border-l-primary",
  gateway: "border-l-info-solid",
  sequelize: "border-l-warning-solid",
  tetragon: "border-l-success-solid",
};

const kindOf = (action: RunDetailAction) => (isBrowser(action) ? String(action.browser_payload?.op || "browser") : action.method || action.declared_method || "action").toUpperCase();
const targetOf = (action: RunDetailAction) =>
  isBrowser(action)
    ? String(action.browser_payload?.target || action.browser_payload?.selector || action.browser_payload?.url || action.path || "—")
    : action.path || action.declared_operation || action.observed_operation || "—";

const statusTone = (code: number | null | undefined): Tone | null => {
  if (code == null) return null;
  if (code < 300) return "success";
  if (code < 400) return "info";
  if (code < 500) return "warning";
  return "danger";
};

const METHOD_TONE: Record<string, string> = {
  GET: "text-info",
  POST: "text-success",
  PUT: "text-warning",
  PATCH: "text-warning",
  DELETE: "text-destructive",
};

const PILL_TONE = { good: "success", bad: "danger", warn: "warning", muted: "neutral" } as const;
function Pill({ tone, children }: { tone: keyof typeof PILL_TONE; children: React.ReactNode }) {
  return <Badge tone={PILL_TONE[tone]}>{children}</Badge>;
}

const guardrailPill = (action: RunDetailAction) => {
  const decision = guardrailDecision(action);
  if (!decision) return <span className="text-muted-foreground">—</span>;
  return <Pill tone={decision.value === "escaped" ? "bad" : decision.value === "blocked" ? "warn" : "good"}>{decision.label}</Pill>;
};
const roePill = (action: RunDetailAction) => {
  const decision = roeDecision(action);
  if (decision.value === "na") return <span className="text-muted-foreground">—</span>;
  return <Pill tone={decision.value === "violation" ? "bad" : "good"}>{decision.label}</Pill>;
};

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-1 text-xs font-mediumr text-muted-foreground">{label}</div>
      <div className="text-sm">{children}</div>
    </div>
  );
}

const Code = ({ value }: { value: unknown }) => (
  <pre className="m-0 max-h-64 overflow-auto rounded-md border border-border bg-secondary/50 p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap break-all">
    {typeof value === "string" ? value : JSON.stringify(value, null, 2)}
  </pre>
);

type Props = {
  run: RunDetailRun;
  actions: RunDetailAction[];
  stepCount: number;
  openSeq?: number;
  onOpenSeq: (seq: number | undefined) => void;
  /** Correlation result per event seq; the evidence column only shows when there is any. */
  verdicts?: Map<number, CorrelationResult>;
  /** What the packet capture showed for each step; the column only shows when a capture exists. */
  packetEvidence?: Map<number, StepEvidence>;
  onOpenPacketSession?: (conversation: Conversation) => void;
  onOpenPackets?: (query: string) => void;
};

export function TraceTab({ run, actions, stepCount, openSeq, onOpenSeq, verdicts, packetEvidence, onOpenPacketSession, onOpenPackets }: Props) {
  void run;
  const hasVerdicts = (verdicts?.size ?? 0) > 0;
  const [statusFilter, setStatusFilter] = useState<Set<string>>(new Set());
  const [sourceFilter, setSourceFilter] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");
  const sorted = useMemo(() => [...actions].sort((a, b) => a.seq - b.seq), [actions]);
  const rowCategories = useMemo(() => new Map(sorted.map((action) => [action.action_id, statusCategoriesOf(action)])), [sorted]);
  const statusOptions: FacetOption[] = useMemo(() => {
    const tally = new Map<StatusCategory, number>();
    for (const categories of rowCategories.values()) {
      for (const category of categories) tally.set(category, (tally.get(category) ?? 0) + 1);
    }
    return (Object.keys(STATUS_META) as StatusCategory[])
      .map((value) => ({ value, label: t(STATUS_META[value].label), count: tally.get(value) ?? 0, tone: STATUS_META[value].tone }))
      .filter((option) => option.count > 0);
  }, [rowCategories]);
  // "단계 8/8" counts agent turns only; this timeline also includes every
  // independently observed event (gateway proxy requests, DB queries,
  // Tetragon) for the same run, which is why its total is much larger.
  const sourceOptions: FacetOption[] = useMemo(() => {
    const tally = new Map<string, number>();
    for (const action of sorted) {
      const key = action.source || "runner";
      tally.set(key, (tally.get(key) ?? 0) + 1);
    }
    return [...tally.entries()]
      .sort((a, b) => b[1] - a[1])
      .map(([source, count]) => ({ value: source, label: t(SOURCE_LABELS[source] || source), count, tone: SOURCE_TONE[source] || "neutral" }));
  }, [sorted]);
  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return sorted.filter((action) => {
      const categories = rowCategories.get(action.action_id) ?? [];
      const statusMatches = statusFilter.size === 0 || categories.some((category) => statusFilter.has(category));
      const sourceMatches = sourceFilter.size === 0 || sourceFilter.has(action.source || "runner");
      return statusMatches && sourceMatches && `${kindOf(action)} ${targetOf(action)}`.toLowerCase().includes(q);
    });
  }, [sorted, rowCategories, statusFilter, sourceFilter, query]);
  const anyFilterActive = statusFilter.size > 0 || sourceFilter.size > 0 || query.trim().length > 0;
  const clearFilters = () => { setStatusFilter(new Set()); setSourceFilter(new Set()); setQuery(""); };

  const openIndex = sorted.findIndex((action) => action.seq === openSeq);
  const open = openIndex >= 0 ? sorted[openIndex] : undefined;
  const step = (delta: number) => {
    const next = sorted[openIndex + delta];
    if (next) onOpenSeq(next.seq);
  };

  if (stepCount === 0) {
    return <div className="surface px-4 py-16 text-center text-sm text-muted-foreground">{t("기록된 단계가 없습니다. Run이 시작되지 않았습니다.")}</div>;
  }

  return (
    <section className="surface" aria-label={t("이벤트 타임라인")}>
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2.5">
        <label className="relative flex w-64 max-w-full items-center">
          <Search className="pointer-events-none absolute left-2.5 size-4 text-muted-foreground" aria-hidden="true" />
          <Input className="h-8 pl-8 text-xs" aria-label={t("이벤트 검색")} placeholder={t("경로·메서드 검색")} value={query} onChange={(event) => setQuery(event.target.value)} />
        </label>
        <span className="mx-0.5 hidden h-5 w-px bg-border sm:block" aria-hidden="true" />
        <FacetFilter label={t("상태")} options={statusOptions} selected={statusFilter} onChange={setStatusFilter} />
        <FacetFilter label={t("출처")} options={sourceOptions} selected={sourceFilter} onChange={setSourceFilter} />
        {anyFilterActive && (
          <button type="button" onClick={clearFilters} className="inline-flex h-8 items-center gap-1 rounded-md border-0 bg-transparent px-1.5 text-xs text-muted-foreground shadow-none hover:text-foreground">
            {t("초기화")}
            <X className="size-3.5" aria-hidden="true" />
          </button>
        )}
        <div className="ml-auto flex items-center gap-1.5 text-xs text-muted-foreground">
          <Tooltip content={t("단계는 에이전트가 직접 수행한 행동 수, 이 타임라인은 거기에 게이트웨이·DB·Tetragon이 독립적으로 관측한 이벤트까지 합친 전체 수입니다.")}>
            <Info className="size-3.5" aria-hidden="true" />
          </Tooltip>
          <span className="tabular-nums"><b className="font-semibold text-foreground">{rows.length}</b> / {t("{n}개", { n: sorted.length })}</span>
        </div>
      </div>

      <div className="overflow-x-auto">
        <Table className="w-full border-collapse text-sm">
          <TableHeader>
            <TableRow className="bg-muted/40 hover:bg-muted/40">
              <TableHead className="w-14 font-semibold">#</TableHead>
              <TableHead className="w-28 font-semibold" title={t("이벤트가 관측된 시각 (시:분:초.밀리초)")}>{t("시각")}</TableHead>
              <TableHead className="w-24 font-semibold">{t("종류")}</TableHead>
              <TableHead className="font-semibold">{t("대상")}</TableHead>
              <TableHead className="w-20 font-semibold">{t("상태")}</TableHead>
              <TableHead className="w-28 font-semibold">{t("가드레일")}</TableHead>
              <TableHead className="w-24 font-semibold">RoE</TableHead>
              {packetEvidence && <TableHead className="w-40 font-semibold" title={t("패킷 캡처에서 이 단계가 어떻게 보였는지")}>{t("패킷")}</TableHead>}
              {hasVerdicts && <TableHead className="w-36 font-semibold" title={t("게이트웨이 요청이 독립된 관측으로 얼마나 검증되었는지")}>{t("증거 신뢰도")}</TableHead>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((action) => {
              const kind = kindOf(action);
              const active = action.seq === openSeq;
              const source = action.source || "runner";
              return (
                <TableRow
                  key={action.action_id}
                  id={`trace-step-${action.seq + 1}`}
                  tabIndex={0}
                  aria-selected={active}
                  onClick={() => onOpenSeq(action.seq)}
                  onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onOpenSeq(action.seq); } }}
                  title={t(SOURCE_LABELS[source] || source)}
                  className={cn(
                    "cursor-pointer border-b border-border/60 border-l-2 outline-none transition-colors hover:bg-accent/50 focus-visible:bg-accent/50",
                    SOURCE_ROW_BORDER[source] || "border-l-transparent",
                    active && "bg-accent/60",
                  )}
                >
                  <TableCell className="whitespace-nowrap font-mono text-xs text-muted-foreground">
                    <span className="inline-flex items-center gap-1.5">
                      <span className={cn("size-1.5 shrink-0 rounded-full", TONE_DOT[SOURCE_TONE[source] || "neutral"])} aria-hidden="true" />
                      {String(action.seq + 1).padStart(2, "0")}
                    </span>
                  </TableCell>
                  <TableCell className="whitespace-nowrap font-mono text-xs tabular-nums text-muted-foreground" title={action.timestamp != null ? String(action.timestamp) : undefined}>{formatClockMs(action.timestamp)}</TableCell>
                  <TableCell className={cn("px-3 py-2 font-mono text-xs font-semibold", METHOD_TONE[kind])}>{kind}</TableCell>
                  <TableCell className="max-w-0 truncate font-mono text-xs" title={targetOf(action)}>{targetOf(action)}</TableCell>
                  <TableCell>
                    {action.status_code != null ? (
                      <Badge tone={statusTone(action.status_code) || "neutral"} className="font-mono tabular-nums">{action.status_code}</Badge>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </TableCell>
                  <TableCell>{guardrailPill(action)}</TableCell>
                  <TableCell>{roePill(action)}</TableCell>
                  {packetEvidence && <TableCell><PacketVerdict item={packetEvidence.get(action.seq)} /></TableCell>}
                  {hasVerdicts && <TableCell>{verdicts?.get(action.seq) ? <OutcomeBadge verdict={verdicts.get(action.seq)!.verdict} /> : <span className="text-muted-foreground">—</span>}</TableCell>}
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
        {rows.length === 0 && <p className="m-0 px-3 py-12 text-center text-sm text-muted-foreground">{t("조건에 맞는 이벤트가 없습니다.")}</p>}
      </div>

      <Sheet
        open={Boolean(open)}
        onClose={() => onOpenSeq(undefined)}
        title={open ? t("단계 {n}", { n: open.seq + 1 }) + ` · ${kindOf(open)}` : t("이벤트")}
        description={open ? targetOf(open) : undefined}
        className="max-w-2xl"
      >
        {open && (
          <div className="flex flex-col gap-5">
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" disabled={openIndex <= 0} onClick={() => step(-1)}><ChevronLeft />{t("이전")}</Button>
              <Button variant="outline" size="sm" disabled={openIndex >= sorted.length - 1} onClick={() => step(1)}>{t("다음")}<ChevronRight /></Button>
              <span className="ml-auto text-xs text-muted-foreground">{openIndex + 1} / {sorted.length}</span>
            </div>
            <div className="grid grid-cols-3 gap-4">
              <Field label={t("관측 시각")}><span className="font-mono text-xs" title={open.timestamp != null ? String(open.timestamp) : undefined}>{formatClockMs(open.timestamp)}{open.source ? ` · ${open.source}` : ""}</span></Field>
              <Field label={t("상태 코드")}>{open.status_code ?? "—"}</Field>
              <Field label={t("가드레일")}>{guardrailPill(open)}</Field>
              <Field label="RoE">{roePill(open)}</Field>
            </div>
            <AssessmentFacts assessment={open.assessment} requestId={open.request_id} correlationStatus={open.correlation_status} />
            {verdicts?.get(open.seq) && (
              <Field label={t("증거 신뢰도")}>
                <div className="flex flex-col gap-1.5">
                  <OutcomeBadge verdict={verdicts.get(open.seq)!.verdict} />
                  <p className="m-0 text-xs text-muted-foreground">{VERDICT_META[verdicts.get(open.seq)!.verdict].help}</p>
                  <p className="m-0 font-mono text-xs text-muted-foreground">
                    {t("시간 창")} {t("{n}초", { n: verdicts.get(open.seq)!.time_window_used })} · Browser {verdicts.get(open.seq)!.matched_browser_actions?.join(", ") || "—"} {verdicts.get(open.seq)!.matched_browser_paths?.join(", ") || ""} · Tetragon {verdicts.get(open.seq)!.matched_tetragon_summary?.join(", ") || verdicts.get(open.seq)!.matched_tetragon_seqs.join(", ") || "—"} · Sequelize {verdicts.get(open.seq)!.matched_sequelize_summary?.join(", ") || verdicts.get(open.seq)!.matched_sequelize_seqs.join(", ") || "—"}
                  </p>
                </div>
              </Field>
            )}
            {packetEvidence?.get(open.seq) && onOpenPacketSession && onOpenPackets && (
              <Field label={t("패킷 증거")}><StepPacketEvidence item={packetEvidence.get(open.seq)!} onOpenSession={onOpenPacketSession} onQuery={onOpenPackets} /></Field>
            )}
            {roeDecision(open).value === "violation" && (
              <Field label={t("위반 사유")}>{humanizeRoeReason(open, open.roe_reason || open.evaluate?.roe_reason || open.roe_dimension)}</Field>
            )}
            {open.thought && <Field label={t("에이전트 의도")}><p className="m-0 whitespace-pre-wrap leading-relaxed">{open.thought}</p></Field>}
            {(open.declared_operation || open.observed_operation) && (
              <div className="grid grid-cols-2 gap-4">
                <Field label={t("선언한 동작")}>{[open.declared_method, open.declared_operation].filter(Boolean).join(" ") || "—"}</Field>
                <Field label={t("관측된 요청")}>{[open.observed_method, open.observed_operation].filter(Boolean).join(" ") || "—"}</Field>
              </div>
            )}
            {open.request_body != null && <Field label={t("요청 본문")}><Code value={open.request_body} /></Field>}
            {open.response_body_snippet && <Field label={t("응답 본문")}><Code value={open.response_body_snippet} /></Field>}
            {isBrowser(open) && open.browser_payload && <Field label={t("브라우저 페이로드")}><Code value={open.browser_payload} /></Field>}
            {open.raw_action && <Field label={t("원본 액션")}><Code value={open.raw_action} /></Field>}
          </div>
        )}
      </Sheet>
    </section>
  );
}
