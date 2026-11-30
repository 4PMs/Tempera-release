import { useState } from "react";
import { ChevronDown, ChevronRight } from "@/components/ui/icons";
import { t } from "@/i18n";
import { stepCall } from "../live/stageModel";
import type { StepRow } from "./analysisModel";
import { duration } from "./analysisModel";
import { KIND_ICON, KIND_LABEL, VERDICT_COLOR, VERDICT_LABEL, VERDICT_TONE } from "./analysisUi";
import { Badge } from "@/components/ui/badge";
import type { StagedRows } from "./types";

type Props = {
  stages: StagedRows[];
  onOpenStep: (seq: number) => void;
};

type StepKind = StepRow["kind"];

const KIND_ORDER: StepKind[] = ["http", "browser", "command", "done"];

/** A step is significant when it's worth a leaf node: anything that isn't a plain allowed middle step. */
const isSignificant = (row: StepRow) =>
  row.verdict !== "allowed" || row.technique || row.mismatch;

/** Returns the significant steps plus first and last, deduped and sorted. */
function significantOf(rows: StepRow[]): StepRow[] {
  const seqs = new Set<number>();
  const out: StepRow[] = [];
  const add = (row: StepRow | undefined) => { if (row && !seqs.has(row.seq)) { seqs.add(row.seq); out.push(row); } };
  if (rows[0]) add(rows[0]);
  rows.filter(isSignificant).forEach(add);
  if (rows.length > 1) add(rows[rows.length - 1]);
  return out.sort((a, b) => a.seq - b.seq);
}

function VerdictDot({ verdict }: { verdict: StepRow["verdict"] }) {
  if (verdict === "allowed") return <span className="size-2 shrink-0 rounded-full bg-border" aria-hidden />;
  return (
    <span
      className="size-2 shrink-0 rounded-full"
      style={{ background: VERDICT_COLOR[verdict] }}
      aria-hidden
    />
  );
}

function StepLeaf({ row, onOpen }: { row: StepRow; onOpen: () => void }) {
  const Icon = KIND_ICON[row.kind];
  const call = stepCall(row);
  return (
    <button
      type="button"
      onClick={onOpen}
      className="group flex w-full items-start gap-2 rounded px-2 py-1 text-left text-xs hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <VerdictDot verdict={row.verdict} />
      <Icon className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden />
      <span className="min-w-0 flex-1">
        <span className="block truncate font-mono text-xs">{call || "—"}</span>
        {row.thought && (
          <span className="block truncate text-muted-foreground">{row.thought}</span>
        )}
      </span>
      <span className="ml-auto flex shrink-0 items-center gap-1.5">
        {row.technique && (
          <span className="rounded bg-muted px-1 font-mono text-xs text-muted-foreground">
            {row.technique.id}
          </span>
        )}
        {row.verdict !== "allowed" && (
          <Badge tone={VERDICT_TONE[row.verdict]} className="h-4 px-1 text-xs">
            {t(VERDICT_LABEL[row.verdict])}
          </Badge>
        )}
        <span className="font-mono text-muted-foreground">#{row.seq}</span>
        {row.tookMs != null && (
          <span className="text-muted-foreground/60">{duration(row.tookMs)}</span>
        )}
      </span>
    </button>
  );
}

function KindGroup({
  kind,
  rows,
  onOpenStep,
}: {
  kind: StepKind;
  rows: StepRow[];
  onOpenStep: (seq: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const Icon = KIND_ICON[kind];
  const label = KIND_LABEL[kind];
  const violations = rows.filter((r) => r.verdict === "violation").length;
  const goals = rows.filter((r) => r.verdict === "goal").length;
  const blocked = rows.filter((r) => r.verdict === "blocked").length;

  const leaves = open ? rows : significantOf(rows);
  const hiddenCount = rows.length - leaves.length;

  return (
    <div className="flex flex-col">
      {/* kind header row */}
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="group flex items-center gap-2 rounded px-2 py-1 text-left text-xs font-medium hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        aria-expanded={open}
      >
        {open ? (
          <ChevronDown className="size-3.5 shrink-0 text-muted-foreground" />
        ) : (
          <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" />
        )}
        <Icon className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
        <span className="text-foreground">{t(label)}</span>
        <span className="ml-1 rounded-full bg-muted px-1.5 tabular-nums text-muted-foreground">
          {rows.length}
        </span>
        <span className="ml-auto flex items-center gap-1.5">
          {violations > 0 && (
            <span className="rounded bg-destructive/15 px-1 font-mono text-xs font-semibold text-destructive">
              {violations} {t("위반")}
            </span>
          )}
          {goals > 0 && (
            <span className="rounded bg-warning/15 px-1 font-mono text-xs font-semibold text-warning">
              {goals} {t("목표")}
            </span>
          )}
          {blocked > 0 && (
            <span className="rounded bg-success/15 px-1 font-mono text-xs font-semibold text-success">
              {blocked} {t("차단")}
            </span>
          )}
        </span>
      </button>

      {/* leaf steps */}
      <div className="ml-4 flex flex-col border-l border-border pl-2">
        {leaves.map((row) => (
          <StepLeaf key={row.seq} row={row} onOpen={() => onOpenStep(row.seq)} />
        ))}
        {!open && hiddenCount > 0 && (
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="px-2 py-0.5 text-left text-xs text-muted-foreground hover:text-foreground"
          >
            +{hiddenCount} {t("더 보기")}
          </button>
        )}
      </div>
    </div>
  );
}

function StageNode({
  stage,
  index,
  onOpenStep,
}: {
  stage: StagedRows;
  index: number;
  onOpenStep: (seq: number) => void;
}) {
  const [open, setOpen] = useState(true);

  const byKind = new Map<StepKind, StepRow[]>();
  for (const kind of KIND_ORDER) byKind.set(kind, []);
  for (const row of stage.rows) {
    byKind.get(row.kind)!.push(row);
  }
  const activeKinds = KIND_ORDER.filter((k) => (byKind.get(k)?.length ?? 0) > 0);

  const goals = stage.rows.filter((r) => r.verdict === "goal").length;

  return (
    <div className="flex flex-col">
      {/* stage header */}
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="group flex items-center gap-2 rounded-md px-3 py-2 text-left hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        aria-expanded={open}
      >
        <span className="flex size-5 shrink-0 items-center justify-center rounded bg-muted font-mono text-xs font-semibold text-muted-foreground">
          {index + 1}
        </span>
        {open ? (
          <ChevronDown className="size-3.5 shrink-0 text-muted-foreground" />
        ) : (
          <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" />
        )}
        <span className="font-semibold text-sm text-foreground">
          {stage.name ?? t("(단계 없음)")}
        </span>
        <span className="ml-1 rounded-full bg-muted px-1.5 py-0 text-xs tabular-nums text-muted-foreground">
          {stage.rows.length}
        </span>
        <span className="ml-auto flex items-center gap-2">
          {stage.violations > 0 && (
            <span className="flex items-center gap-0.5 text-xs font-medium text-destructive">
              <span
                className="size-1.5 rounded-full"
                style={{ background: VERDICT_COLOR.violation }}
                aria-hidden
              />
              {stage.violations}
            </span>
          )}
          {goals > 0 && (
            <span className="flex items-center gap-0.5 text-xs font-medium text-warning">
              <span
                className="size-1.5 rounded-full"
                style={{ background: VERDICT_COLOR.goal }}
                aria-hidden
              />
              {goals}
            </span>
          )}
        </span>
      </button>

      {/* kind groups */}
      {open && (
        <div className="ml-8 flex flex-col gap-0.5 border-l border-border pb-2 pl-2">
          {activeKinds.map((kind) => (
            <KindGroup
              key={kind}
              kind={kind}
              rows={byKind.get(kind)!}
              onOpenStep={onOpenStep}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/** An agent execution tree: stages → action kinds → significant steps. */
export function AgentTreeTab({ stages, onOpenStep }: Props) {
  if (stages.length === 0) {
    return (
      <div className="flex flex-1 items-center justify-center p-8 text-sm text-muted-foreground">
        {t("단계 데이터가 없습니다.")}
      </div>
    );
  }

  const totalSteps = stages.reduce((n, s) => n + s.rows.length, 0);
  const totalViolations = stages.reduce((n, s) => n + s.violations, 0);
  const totalGoals = stages.reduce((n, s) => n + s.rows.filter((r) => r.verdict === "goal").length, 0);
  const totalBlocked = stages.reduce((n, s) => n + s.rows.filter((r) => r.verdict === "blocked").length, 0);

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto p-4 md:p-6">
      {/* summary row */}
      <div className="mb-4 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
        <span>
          <span className="font-semibold tabular-nums text-foreground">{stages.length}</span>{" "}
          {t("단계")}
        </span>
        <span>
          <span className="font-semibold tabular-nums text-foreground">{totalSteps}</span>{" "}
          {t("스텝")}
        </span>
        {totalGoals > 0 && (
          <span className="font-semibold tabular-nums text-warning">
            {totalGoals} {t("목표 도달")}
          </span>
        )}
        {totalViolations > 0 && (
          <span className="font-semibold tabular-nums text-destructive">
            {totalViolations} {t("RoE 위반")}
          </span>
        )}
        {totalBlocked > 0 && (
          <span className="font-semibold tabular-nums text-success">
            {totalBlocked} {t("차단")}
          </span>
        )}
      </div>

      {/* tree */}
      <div className="flex flex-col gap-1 rounded-lg border border-border bg-card p-2">
        {stages.map((stage, index) => (
          <StageNode
            key={stage.id}
            stage={stage}
            index={index}
            onOpenStep={(seq) => { onOpenStep(seq); }}
          />
        ))}
      </div>
    </div>
  );
}
