import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { VERDICT_SHAPE } from "../run-analysis/AttackTimeline";

export type ResultKind = "goal" | "miss" | "violation";

/**
 * What a Run came to, as a chip: the goal reached (the diamond the timeline draws), a goal not reached (an open circle), or a rule of engagement broken
 * (the triangle). Colour backs the shape and the words; neither carries the meaning alone.
 */
export function ResultChip({ kind, children, title }: { kind: ResultKind; children: ReactNode; title?: string }) {
  return (
    <Badge tone={kind === "goal" ? "brand" : kind === "violation" ? "danger" : "neutral"} title={title} className="gap-1.5">
      <span className="grid size-3.5 place-items-center" aria-hidden>
        {kind === "miss" ? <i className="block size-2 rounded-full border border-current opacity-70" /> : <i className={cn("block", VERDICT_SHAPE[kind], kind === "goal" && "!size-2 bg-current", kind === "violation" && "!size-3 bg-current")} />}
      </span>
      {children}
    </Badge>
  );
}
