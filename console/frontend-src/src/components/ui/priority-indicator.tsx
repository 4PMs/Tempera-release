import { cn } from "@/lib/utils";

export type Priority = "low" | "medium" | "high";
const FILLED: Record<Priority, number> = { low: 1, medium: 2, high: 3 };

/**
 * Logpresso's PriorityIndicator: three segments, one to three filled for low, medium and high. It shows a level at a glance in a list where a
 * coloured dot would only say "something"; the colour (`tone`) follows tokens.md and the text label stays beside it, never colour alone.
 */
export function PriorityIndicator({ priority, tone = "bg-muted-foreground", label, className }: { priority: Priority; tone?: string; label: string; className?: string }) {
  return (
    <span role="img" aria-label={label} title={label} className={cn("inline-flex items-center gap-0.5", className)}>
      {[1, 2, 3].map((segment) => <i key={segment} className={cn("h-3 w-1 rounded-[1px]", segment <= FILLED[priority] ? tone : "bg-border")} aria-hidden />)}
    </span>
  );
}
