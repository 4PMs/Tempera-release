import { t } from "@/i18n";
import type { StagedRows } from "../analysis/types";
import { STEP_COLOR } from "./verdictStyle";

/** The kill chain as OpenAEV's timeline: a disk per stage joined by a line, the stage the goal was reached in filled. */
export function KillChainDisks({ stages }: { stages: StagedRows[] }) {
  if (stages.length === 0) return <span>—</span>;
  const line = "color-mix(in srgb, var(--primary) 45%, transparent)";
  return (
    <div className="flex items-start overflow-x-auto py-1">
      {stages.map((stage, index) => {
        const verdicts = new Set(stage.rows.map((row) => row.verdict));
        const goal = verdicts.has("goal");
        const color = verdicts.has("violation") ? STEP_COLOR.violation : "var(--primary)";
        return (
          <div key={stage.id} className="flex min-w-[96px] flex-1 flex-col items-center gap-1.5">
            <div className="flex w-full items-center">
              <span className="h-0.5 flex-1 rounded" style={{ background: index === 0 ? "transparent" : line }} />
              <span className="grid size-8 shrink-0 place-items-center rounded-full border-[1.5px] text-sm font-semibold tabular-nums" style={{ borderColor: color, color: goal ? "var(--primary-foreground)" : color, background: goal ? color : `color-mix(in srgb, ${color} 12%, transparent)` }}>{index + 1}</span>
              <span className="h-0.5 flex-1 rounded" style={{ background: index === stages.length - 1 ? "transparent" : line }} />
            </div>
            <span className="max-w-full truncate px-1 text-xs text-muted-foreground" title={stage.name ?? undefined}>{stage.name ?? t("단계")}</span>
          </div>
        );
      })}
    </div>
  );
}
