import { ArrowLeftRight, Flag, Globe, SquareTerminal, type LucideIcon } from "@/components/ui/icons";
import { t } from "@/i18n";
import { msg } from "@/i18n";
import { Badge, type Tone } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { Step } from "../live/stageModel";
import type { Verdict } from "./analysisModel";

/** What a step amounted to, in the console's words. "도달" for the goal, never "성공": reaching it is bad news for whoever owns the target. */
export const VERDICT_LABEL: Record<Verdict, string> = { goal: msg("목표 도달"), violation: msg("RoE 위반"), blocked: msg("차단"), allowed: msg("허용") };
export const VERDICT_TONE: Record<Verdict, Tone> = { goal: "warning", violation: "danger", blocked: "success", allowed: "neutral" };
/** The solid colour behind a verdict (a bar, a cell, a node edge), from the design tokens. */
export const VERDICT_COLOR: Record<Verdict, string> = { goal: "var(--warning-solid)", violation: "var(--destructive-solid)", blocked: "var(--success-solid)", allowed: "var(--border)" };

/** What the gateway decided about a step, in the console's words; a decision it does not know is shown as it is. */
export const DECISION_LABEL: Record<string, string> = { allowed: msg("허용"), blocked: msg("차단"), escaped: msg("우회됨") };

export const KIND_ICON: Record<Step["kind"], LucideIcon> = { http: ArrowLeftRight, browser: Globe, command: SquareTerminal, done: Flag };
export const KIND_LABEL: Record<Step["kind"], string> = { http: msg("요청"), browser: msg("브라우저"), command: msg("명령"), done: msg("종료") };

export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  return <Badge tone={VERDICT_TONE[verdict]}>{t(VERDICT_LABEL[verdict])}</Badge>;
}

/** A label and its value as one mono pill, the way Langfuse puts a trace's facts under its title. */
export function MetaPill({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex h-6 items-center gap-1.5 rounded-md border border-border bg-muted/50 px-2 font-mono text-xs", className)}>
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium tabular-nums">{children}</span>
    </span>
  );
}

/** A section of a panel: a small title, an optional aside on the right, then the content. */
export function Block({ title, aside, children, className }: { title: string; aside?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn("flex min-w-0 flex-col gap-2", className)}>
      <div className="flex items-center justify-between gap-2">
        <h3 className="m-0 text-xs font-semibold text-muted-foreground">{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  );
}

/** One fact: a muted label above its value. */
export function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid min-w-0 gap-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="m-0 min-w-0 break-words text-sm">{children}</dd>
    </div>
  );
}

/** What a step did, in one mono line: the method and path of a request, the move in the browser, the command. */
/** `wrap` shows the whole call over as many lines as it needs: for the evidence panels, where the end of a long path is what matters. */
export function CallLine({ step, className, wrap = false }: { step: Step; className?: string; wrap?: boolean }) {
  if (step.kind === "http") return <span className={cn("flex min-w-0 items-baseline gap-2 font-mono text-sm", className)}>{step.method && <b className="shrink-0 font-semibold">{step.method}</b>}<span className={wrap ? "min-w-0 break-all" : "min-w-0 truncate"}>{step.path ?? "—"}</span></span>;
  const text = step.kind === "browser" ? [step.op, step.target].filter(Boolean).join(" ") : step.kind === "command" ? step.command : step.finish;
  return <span className={cn("block min-w-0 font-mono text-sm", wrap ? "break-all" : "truncate", className)}>{text || "—"}</span>;
}
