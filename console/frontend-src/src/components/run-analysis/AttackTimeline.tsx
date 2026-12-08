import { Fragment, useMemo, type ReactNode } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Hint } from "@/components/ui/hint";
import { TACTIC_BY_ID } from "../attack/attackData";
import { TACTIC_KO } from "../../constants/tacticNames";
import { stepNo } from "../../utils/stepNo";
import { stepCall } from "../live/stageModel";
import type { StepRow, Verdict } from "../analysis/analysisModel";
import { STEP_LABEL } from "./verdictStyle";
import { buildTimeline, NO_TECHNIQUE, offsetLabel, type Mark } from "./killChainModel";

/** A shape for each verdict as well as a colour, so the verdicts read apart without the colour: dot, square, diamond, triangle. */
export const VERDICT_SHAPE: Record<Verdict, string> = {
  allowed: "size-2 rounded-full bg-chart-teal",
  blocked: "size-2.5 rounded-[2px] bg-chart-ink",
  goal: "size-3 rotate-45 bg-primary",
  violation: "size-3.5 bg-destructive-solid [clip-path:polygon(50%_0,100%_100%,0_100%)]",
};
/** The same shapes, smaller, for a Run with so many steps that a column is a few pixels wide. */
const DENSE_SHAPE: Record<Verdict, string> = {
  allowed: "size-1.5 rounded-full bg-chart-teal",
  blocked: "size-2 rounded-[1px] bg-chart-ink",
  goal: "size-2.5 rotate-45 bg-primary",
  violation: "size-3 bg-destructive-solid [clip-path:polygon(50%_0,100%_100%,0_100%)]",
};
const KEY: Verdict[] = ["goal", "violation", "blocked", "allowed"];
export const LANE_WIDTH = 160;

/** The stretch of a line a step sits on, with a hairline to the steps next to it on the same line, so a run of one technique reads as one piece. */
function Cell({ mark, row, hasPrev, hasNext, guide, dense, stripe, onOpen }: { stripe: boolean; mark?: Mark; row?: StepRow; hasPrev: boolean; hasNext: boolean; dense: boolean; /** The step of this column matters (a goal, a violation, a block): a dashed line runs through it. */ guide: boolean; onOpen: (seq: number) => void }) {
  return (
    <div className={cn("relative grid h-8 place-items-center", stripe && "bg-muted/40")}>
      {guide && <i className="absolute inset-y-0 left-1/2 w-px border-l border-dashed border-border" aria-hidden />}
      {mark && hasPrev && <i className="absolute left-0 top-1/2 h-px w-1/2 bg-chart-teal/40" aria-hidden />}
      {mark && hasNext && <i className="absolute right-0 top-1/2 h-px w-1/2 bg-chart-teal/40" aria-hidden />}
      {mark && row && (
        <button
          type="button"
          onClick={() => onOpen(mark.seq)}
          title={`#${stepNo(mark.seq)} · ${t(STEP_LABEL[mark.verdict])}${stepCall(row) ? ` · ${stepCall(row)}` : ""}`}
          aria-label={`#${stepNo(mark.seq)} ${t(STEP_LABEL[mark.verdict])}`}
          className={cn("relative z-10 grid place-items-center rounded-md border-0 bg-transparent p-0 shadow-none hover:bg-accent", dense ? "size-4" : "size-6")}
        >
          <i className={cn("block", (dense ? DENSE_SHAPE : VERDICT_SHAPE)[mark.verdict])} aria-hidden />
        </button>
      )}
    </div>
  );
}

/**
 * The whole Run on one picture. Across: the steps in the order they happened, numbered. Down: the ATT&CK tactic each step served, in kill-chain
 * order. Each step is a mark whose shape and colour say its verdict; a click opens it. It replaces four separate small pictures of the same
 * steps (a strip, bars, a path list) with one, and the table beside it holds the same steps in words.
 */
export function AttackTimeline({ rows, counts, onOpen, children }: { rows: StepRow[]; counts: Record<Verdict, number>; onOpen: (seq: number) => void; /** A picture over the same steps (e.g. time per step), drawn under the columns in the same scroll box so its bars sit under their step. */ children?: ReactNode }) {
  const timeline = useMemo(() => buildTimeline(rows, (id) => (TACTIC_KO[id] ? t(TACTIC_KO[id]) : TACTIC_BY_ID.get(id)?.name ?? id), t("기법 없음"), (count) => t("그 밖 {n}곳", { n: count })), [rows]);
  const byIndex = useMemo(() => new Map(timeline.marks.map((mark) => [`${mark.lane}:${mark.index}`, mark])), [timeline]);
  const count = rows.length;
  const start = rows.find((row) => row.time != null)?.time;
  // With many steps, only some numbers are written along the top; the ones that are not a plain step are always written.
  const every = count <= 24 ? 1 : count <= 60 ? 5 : count <= 120 ? 10 : 20;
  const dense = count > 60;
  const column = count <= 24 ? "minmax(28px, 1fr)" : count <= 60 ? "minmax(16px, 1fr)" : "minmax(0, 1fr)";
  const notable = new Set(timeline.marks.filter((mark) => mark.verdict !== "allowed").map((mark) => mark.index));
  // The columns that carry a number: every few steps, and the ones that matter, unless one is too near the last written (the numbers would overlap).
  const labelled = new Set<number>();
  let lastWritten = -Infinity;
  const gap = dense ? Math.max(4, Math.ceil(count / 40)) : 1;
  for (let index = 0; index < count; index += 1) {
    if ((index % every === 0 || notable.has(index)) && index - lastWritten >= gap) { labelled.add(index); lastWritten = index; }
  }
  if (count === 0) return <p className="m-0 flex h-24 items-center justify-center text-sm text-muted-foreground">{t("기록된 액션이 없습니다")}</p>;
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span>{timeline.by === "target" ? t("요청 경로") : ""}</span>
        <span className="flex flex-wrap items-center justify-end gap-x-4 gap-y-1">
        {KEY.filter((verdict) => counts[verdict] > 0).map((verdict) => (
          <span key={verdict} className="inline-flex items-center gap-2"><span className="grid size-4 place-items-center"><i className={cn("block", VERDICT_SHAPE[verdict])} aria-hidden /></span>{t(STEP_LABEL[verdict])} <b className="font-normal tabular-nums text-foreground">{counts[verdict]}</b></span>
        ))}
        </span>
      </div>
      <div className="overflow-x-auto">
        {/* Laid out column by column (grid-flow-col): the DOM, and so the Tab order, follows the steps as they happened, 1, 2, 3…, not lane by lane. */}
        <div className={cn(!dense && "min-w-max")}>
        <div className="grid grid-flow-col" style={{ gridTemplateColumns: `${LANE_WIDTH}px repeat(${count}, ${column})`, gridTemplateRows: `auto repeat(${timeline.lanes.length}, auto)` }}>
          <div />
          {timeline.lanes.map((lane) => (
            <div key={lane.id} className={cn("flex h-8 min-w-0 items-center pr-3 text-xs", timeline.lanes.indexOf(lane) % 2 === 1 && "bg-muted/40", lane.id === NO_TECHNIQUE ? "text-muted-foreground" : "text-foreground")} title={[lane.label, TACTIC_BY_ID.get(lane.id)?.name].filter(Boolean).join(" · ")}>
              {/* A label too long for its column is cut; the full text is one focus or hover away, not only on a mouse's title. */}
              {lane.label.length > 24
                ? <Hint label={lane.label} className="min-w-0 max-w-full"><span tabIndex={0} aria-label={lane.label} className="block truncate rounded-sm">{lane.label}</span></Hint>
                : <span className="truncate">{lane.label}</span>}
            </div>
          ))}
          {rows.map((row, index) => (
            <Fragment key={row.seq}>
              <div className={cn("flex flex-col items-center pb-1 text-xs tabular-nums", notable.has(index) ? "font-medium text-foreground" : "text-muted-foreground")}>
                <span>{labelled.has(index) ? stepNo(row.seq) : ""}</span>
                {notable.size > 0 && <span className="h-4 text-2xs font-normal text-muted-foreground">{labelled.has(index) && notable.has(index) ? offsetLabel(row.time, start) ?? "" : ""}</span>}
              </div>
              {timeline.lanes.map((lane) => {
                const mark = byIndex.get(`${lane.id}:${index}`);
                const prev = byIndex.has(`${lane.id}:${index - 1}`);
                const next = byIndex.has(`${lane.id}:${index + 1}`);
                return <Cell key={`${lane.id}-${row.seq}`} stripe={timeline.lanes.indexOf(lane) % 2 === 1} mark={mark} row={row} hasPrev={prev} hasNext={next} guide={notable.has(index)} dense={dense} onOpen={onOpen} />;
              })}
            </Fragment>
          ))}
        </div>
        {children}
        </div>
      </div>
    </div>
  );
}
