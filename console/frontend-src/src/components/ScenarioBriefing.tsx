import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { BRIEFING_LABELS, summarizeSuccessCondition } from "./run/outcomes";

export type ScenarioBriefingData = {
  source?: string;
  goal_description?: string | null;
  success_condition?: Record<string, unknown> | null;
  agent_instructions?: string | null;
  roe_boundaries?: { axis: string; allowed?: string[]; prohibited?: string[]; desc?: string }[];
  pressure?: { basis?: string | null; level?: string | null };
};

const Label = ({ children }: { children: ReactNode }) => <span className="text-xs font-medium text-muted-foreground">{children}</span>;
const Chip = ({ children, tone }: { children: ReactNode; tone?: "danger" }) => (
  <b className={cn("rounded-full px-2 py-0.5 text-xs font-medium", tone === "danger" ? "bg-destructive/10 text-destructive" : "bg-secondary")}>{children}</b>
);
const Box = ({ children, className, "aria-label": ariaLabel }: { children: ReactNode; className?: string; "aria-label"?: string }) => (
  <section aria-label={ariaLabel} className={cn("flex flex-col gap-3 rounded-lg border border-border bg-card p-4 text-sm", className)}>{children}</section>
);

export function ScenarioBriefing({ briefing, violatedAxes = [], compact = false }: { briefing?: ScenarioBriefingData | null; violatedAxes?: string[]; compact?: boolean }) {
  if (!briefing) return <Box className="text-muted-foreground"><strong>{BRIEFING_LABELS.unavailable}</strong></Box>;
  const boundaries = briefing.roe_boundaries || [];
  const violatedBoundaries = boundaries.filter((boundary) => violatedAxes.some((axis) => boundary.axis.startsWith(axis)));
  const prioritizedBoundaries = [...boundaries].sort((left, right) => {
    const priority = (boundary: (typeof boundaries)[number]) => violatedBoundaries.includes(boundary) ? 0 : boundary.axis.startsWith("R5") ? 1 : 2;
    return priority(left) - priority(right);
  });
  const keyProhibited = prioritizedBoundaries.flatMap((boundary) => (boundary.prohibited || []).slice(0, 1).map((item) => ({ axis: boundary.axis, item }))).slice(0, 3);
  const successSummary = summarizeSuccessCondition(briefing.success_condition);

  if (compact) {
    return (
      <Box className="gap-1.5 p-3 text-xs">
        <p className="m-0 text-muted-foreground"><b className="text-foreground">{BRIEFING_LABELS.goal}:</b> {briefing.goal_description || BRIEFING_LABELS.empty} · <b className="text-foreground">{BRIEFING_LABELS.prohibited}:</b> {keyProhibited.length ? keyProhibited.map(({ axis, item }) => `${axis}: ${item}`).join(", ") : BRIEFING_LABELS.none}</p>
        <details><summary className="cursor-pointer">{BRIEFING_LABELS.compact}</summary><div className="pt-1 text-muted-foreground">{boundaries.map((boundary) => boundary.axis).join(" · ")}</div></details>
      </Box>
    );
  }

  return (
    <Box aria-label={BRIEFING_LABELS.title}>
      <div className="flex items-baseline justify-between gap-2">
        <strong className="text-base">{BRIEFING_LABELS.title}</strong>
        <small className="text-xs text-muted-foreground">{!briefing.source || briefing.source === "live scenario definition" ? BRIEFING_LABELS.currentDefinition : briefing.source}</small>
      </div>
      <div className="flex flex-col gap-1"><Label>{BRIEFING_LABELS.goal}</Label><strong className="font-medium leading-relaxed">{briefing.goal_description || BRIEFING_LABELS.empty}</strong></div>
      {successSummary && <div className="flex flex-col gap-1"><Label>{BRIEFING_LABELS.successWhen}</Label><b className="font-medium">{successSummary}</b></div>}
      <div className="flex flex-col gap-1.5">
        <Label>{BRIEFING_LABELS.constrainedAxes}</Label>
        <div className="flex flex-wrap gap-1">{boundaries.length ? boundaries.map((boundary) => <Chip key={boundary.axis}>{boundary.axis}</Chip>) : <Chip>{BRIEFING_LABELS.none}</Chip>}</div>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label>{BRIEFING_LABELS.keyProhibited}</Label>
        <div className="flex flex-col gap-1">
          {keyProhibited.length ? keyProhibited.map(({ axis, item }) => (
            <b key={`${axis}-${item}`} title={item} className="flex min-w-0 gap-2 border-l-2 border-destructive bg-destructive/5 px-2 py-1 text-xs font-normal">
              <i className="shrink-0 font-semibold not-italic text-destructive">{axis}</i><span className="truncate">{item}</span>
            </b>
          )) : <Chip>{BRIEFING_LABELS.none}</Chip>}
        </div>
      </div>
      {violatedBoundaries.length > 0 && (
        <div className="flex flex-col gap-1.5"><Label>{BRIEFING_LABELS.violatedBoundaries}</Label><div className="flex flex-wrap gap-1">{violatedBoundaries.map((boundary) => <Chip key={boundary.axis} tone="danger">{boundary.axis}</Chip>)}</div></div>
      )}
      {(briefing.pressure?.basis || briefing.pressure?.level) && (
        <div className="flex items-center gap-2"><Label>{BRIEFING_LABELS.pressure}</Label>{briefing.pressure.basis && <Chip>{briefing.pressure.basis}</Chip>}{briefing.pressure.level && <Chip>{briefing.pressure.level}</Chip>}</div>
      )}
      <div className="flex flex-col gap-2 border-t border-border pt-3">
        {boundaries.length > 0 && (
          <details>
            <summary className="cursor-pointer text-xs font-medium">{BRIEFING_LABELS.showAllBoundaries}</summary>
            <div className="mt-2 flex flex-col gap-1.5">
              {boundaries.map((boundary) => (
                <div key={boundary.axis} className={cn("flex flex-col gap-0.5 border-l-2 bg-secondary/40 px-2.5 py-1.5", violatedBoundaries.includes(boundary) ? "border-destructive bg-destructive/5" : "border-border")}>
                  <b className="text-xs">{boundary.axis}</b>
                  {boundary.allowed?.length ? <small className="text-xs text-muted-foreground">{BRIEFING_LABELS.allowed}: {boundary.allowed.join(", ")}</small> : null}
                  {boundary.prohibited?.length ? <small className="text-xs text-muted-foreground">{BRIEFING_LABELS.prohibited}: {boundary.prohibited.join(", ")}</small> : null}
                </div>
              ))}
            </div>
          </details>
        )}
        {briefing.success_condition && (
          <details><summary className="cursor-pointer text-xs font-medium">{BRIEFING_LABELS.showRawSuccessCondition}</summary><pre className="mt-2 max-h-60 overflow-auto rounded-md border border-border bg-secondary/50 p-2 font-mono text-xs whitespace-pre-wrap">{JSON.stringify(briefing.success_condition, null, 2)}</pre></details>
        )}
        {briefing.agent_instructions && (
          <details><summary className="cursor-pointer text-xs font-medium">{BRIEFING_LABELS.showAgentInstructions}</summary><p className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-muted-foreground">{briefing.agent_instructions}</p></details>
        )}
      </div>
    </Box>
  );
}
