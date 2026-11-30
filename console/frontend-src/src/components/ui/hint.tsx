import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Tooltip } from "@/components/ui/tremor/Tooltip";

/**
 * Wraps an element with a hint, opt-in per element. The bubble is Tremor's Tooltip (dark in light mode, light in dark mode, an
 * arrow toward the anchor); `label` is the line, `detail` a smaller second line, `side="right"` suits a narrow rail.
 */
export function Hint({ label, detail, children, className, side, disabled }: { label: ReactNode; detail?: ReactNode; children: ReactNode; className?: string; side?: "right"; disabled?: boolean }) {
  const anchor = <span className={cn("inline-flex", className)}>{children}</span>;
  if (disabled) return anchor;
  return (
    <Tooltip asChild side={side ?? "top"} content={<><span className="font-medium">{label}</span>{detail && <span className="mt-0.5 block text-xs opacity-70">{detail}</span>}</>}>
      {anchor}
    </Tooltip>
  );
}
