import type { ReactNode } from "react";
import { ArrowDownRight, ArrowUpRight, Minus } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { TONE_DOT } from "./badge";
import { Skeleton } from "./skeleton";

type Tone = "good" | "bad" | "neutral";
export type StatDelta = { text: string; tone: Tone; direction: "up" | "down" | "flat"; title?: string };

const CHIP: Record<Tone, string> = { good: "bg-success/10 text-success", bad: "bg-destructive/10 text-destructive", neutral: "bg-secondary text-muted-foreground" };
const DOT: Record<Tone, string> = { good: TONE_DOT.success, bad: TONE_DOT.danger, neutral: "" };

/** Arrow + text chip for a period-over-period change. */
export function DeltaChip({ delta }: { delta: StatDelta }) {
  const Icon = delta.direction === "up" ? ArrowUpRight : delta.direction === "down" ? ArrowDownRight : Minus;
  return (
    <span title={delta.title} className={cn("inline-flex items-center gap-0.5 rounded px-1 py-px text-xs font-medium tabular-nums", CHIP[delta.tone])}>
      <Icon className="size-3" />{delta.text}
    </span>
  );
}

/**
 * Headline numbers as one ruled band, the way Security Onion and Wazuh show them: cells share a border and a row, so four
 * figures cost one line of height instead of four cards.
 */
export function StatStrip({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn("grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-border bg-border lg:auto-cols-fr lg:grid-flow-col max-lg:[&>:last-child:nth-child(odd)]:col-span-2", className)}>
      {children}
    </div>
  );
}

/** One figure: a label, the number, an optional change chip, and a one-line caption. `tone` only tints the dot beside the label. */
export function Stat({ label, value, sub, delta, tone = "neutral", loaded = true, help }: { label: string; value: string; sub?: string; delta?: StatDelta | null; tone?: Tone; loaded?: boolean; help?: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5 bg-card px-4 py-3">
      <span className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground" title={help}>
        {tone !== "neutral" && <i className={cn("size-1.5 shrink-0 rounded-full", DOT[tone])} aria-hidden="true" />}
        <span className="truncate">{label}</span>
      </span>
      <span className="flex items-baseline gap-2">
        {loaded ? <span className="truncate text-2xl font-semibold leading-tight tabular-nums">{value}</span> : <Skeleton className="my-1 h-6 w-16" />}
        {loaded && delta && <DeltaChip delta={delta} />}
      </span>
      {sub && <span className="truncate text-xs text-muted-foreground">{sub}</span>}
    </div>
  );
}
