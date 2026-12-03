import { cn } from "@/lib/utils";

/** A thin bar showing a share from 0 to 1 in one colour (a Tailwind background class) on a quiet track. Not a chart: it sits under a figure that already says the number. */
export function ShareBar({ share, tone, className }: { share: number | null; tone: string; className?: string }) {
  return (
    <div className={cn("h-1.5 w-full overflow-hidden rounded-full bg-muted", className)} role="presentation">
      {share != null && share > 0 && <div className={cn("h-full rounded-full", tone)} style={{ width: `${Math.max(Math.min(share, 1) * 100, 2)}%` }} />}
    </div>
  );
}
