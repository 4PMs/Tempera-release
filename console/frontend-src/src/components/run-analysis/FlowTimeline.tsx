import { useMemo } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { duration, type StepRow } from "../analysis/analysisModel";
import { targetOf } from "./flowModel";
import { VERDICT_SHAPE } from "./AttackTimeline";
import { STEP_LABEL } from "./verdictStyle";
import { stepNo } from "../../utils/stepNo";

const MAX_LANES = 14;
const LABEL = 208;

const at = (value: string | number | undefined): number => (typeof value === "number" ? value : value ? Date.parse(value) : NaN);
const clock = (ms: number) => { const seconds = Math.max(0, Math.round(ms / 1000)); return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`; };
/** A tick step that leaves about six to ten ticks along the axis. */
const tickEvery = (totalMs: number) => [5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600].map((s) => s * 1000).find((ms) => totalMs / ms <= 10) ?? 3600_000;

/**
 * The Run on a real time axis, by place: one line for each endpoint the agent acted on, every step a shape at the moment it happened with a bar
 * for how long it took. What the summary's timeline (steps in order, by tactic) cannot show: where the time went, where the agent waited or
 * thought, and how long it stayed on one place before moving on.
 */
export function FlowTimeline({ rows, selected, onSelect }: { rows: StepRow[]; selected?: number; onSelect: (seq: number) => void }) {
  const model = useMemo(() => {
    const acting = rows.filter((row) => row.kind !== "done" && Number.isFinite(at(row.time)));
    if (acting.length === 0) return null;
    const t0 = Math.min(...acting.map((row) => at(row.time)));
    const t1 = Math.max(...acting.map((row) => at(row.time) + (row.tookMs ?? 0)));
    const order: string[] = [];
    const count = new Map<string, number>();
    for (const row of acting) { const place = targetOf(row) ?? "—"; if (!count.has(place)) order.push(place); count.set(place, (count.get(place) ?? 0) + 1); }
    // The places with the most steps keep their own line; the rest share one, so a Run that touched fifty places stays readable.
    const keep = new Set([...order].sort((a, b) => (count.get(b) ?? 0) - (count.get(a) ?? 0)).slice(0, MAX_LANES));
    const lanes = order.filter((place) => keep.has(place));
    const rest = order.length - lanes.length;
    return { acting, t0, total: Math.max(t1 - t0, 1000), lanes, rest, keep };
  }, [rows]);

  if (!model) return <p className="m-0 p-6 text-sm text-muted-foreground">{t("이 Run에는 시각이 기록되지 않았습니다")}</p>;
  const { acting, t0, total, lanes, rest, keep } = model;
  const laneOf = (row: StepRow) => { const place = targetOf(row) ?? "—"; return keep.has(place) ? place : "__rest"; };
  const allLanes = rest > 0 ? [...lanes, "__rest"] : lanes;
  const every = tickEvery(total);
  const ticks = Array.from({ length: Math.floor(total / every) + 1 }, (_, index) => index * every);
  const pct = (ms: number) => `${(ms / total) * 100}%`;
  const grid = { gridTemplateColumns: `${LABEL}px minmax(0, 1fr)` };

  return (
    <div className="overflow-x-auto p-4">
      <div className="min-w-[640px]">
        <div className="grid text-xs tabular-nums text-muted-foreground" style={grid}>
          <span className="pb-1.5">{t("지점")}</span>
          <div className="relative h-5">{ticks.map((ms) => <span key={ms} className="absolute top-0 -translate-x-1/2 font-mono" style={{ left: pct(ms) }}>{clock(ms)}</span>)}</div>
        </div>
        {allLanes.map((lane) => {
          const mine = acting.filter((row) => laneOf(row) === lane);
          const first = mine[0] ? at(mine[0].time) - t0 : 0;
          const last = mine.length ? Math.max(...mine.map((row) => at(row.time) - t0 + (row.tookMs ?? 0))) : 0;
          const label = lane === "__rest" ? t("그 밖 {n}곳", { n: rest }) : lane;
          return (
            <div key={lane} className="grid items-center border-t border-border/60" style={grid}>
              <span className="truncate pr-3 font-mono text-xs" title={label}>{label}<span className="ml-1.5 text-muted-foreground">{mine.length}</span></span>
              <div className="relative h-9">
                {ticks.map((ms) => <i key={ms} className="absolute inset-y-0 w-px bg-border/50" style={{ left: pct(ms) }} aria-hidden />)}
                {mine.length > 1 && <i className="absolute top-1/2 h-px bg-border" style={{ left: pct(first), width: pct(last - first) }} aria-hidden />}
                {mine.map((row) => {
                  const start = at(row.time) - t0;
                  const chosen = row.seq === selected;
                  return (
                    <button
                      key={row.seq}
                      type="button"
                      onClick={() => onSelect(row.seq)}
                      title={`#${stepNo(row.seq)} · ${t(STEP_LABEL[row.verdict])} · ${clock(start)}${row.tookMs != null ? ` · ${duration(row.tookMs)}` : ""}`}
                      aria-pressed={chosen}
                      className="absolute top-1/2 -translate-y-1/2 cursor-pointer border-0 bg-transparent p-0 shadow-none"
                      style={{ left: pct(start) }}
                    >
                      {row.tookMs != null && row.tookMs > 0 && <i className={cn("absolute left-0 top-1/2 h-1.5 -translate-y-1/2 rounded-sm", row.verdict === "allowed" ? "bg-muted-foreground/30" : "bg-chart-ink/50")} style={{ width: `max(${pct(row.tookMs)}, 3px)` }} aria-hidden />}
                      <span className={cn("relative z-10 grid size-5 -translate-x-1/2 place-items-center rounded-md transition-colors hover:bg-accent", chosen && "bg-accent ring-1 ring-primary")}><i className={cn("block", VERDICT_SHAPE[row.verdict])} aria-hidden /></span>
                    </button>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
