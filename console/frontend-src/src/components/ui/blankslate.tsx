import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * Empty state, in the order Logpresso's Blankslate fixes: title, description, sub-label, then one primary action and one text action.
 * It centres a vertical stack in whatever surface it sits in, and says what is missing and the way out, never a bare "nothing".
 */
export function Blankslate({ title, description, subLabel, primary, secondary, className, tall }: { tall?: boolean; title: string; description?: string; subLabel?: string; primary?: ReactNode; secondary?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-1.5 px-4 py-8 text-center", tall && "min-h-[360px] flex-1", className)}>
      <p className="m-0 text-sm font-semibold">{title}</p>
      {description && <p className="m-0 max-w-sm text-sm text-muted-foreground">{description}</p>}
      {subLabel && <p className="m-0 text-xs text-muted-foreground">{subLabel}</p>}
      {(primary || secondary) && <div className="mt-2 flex flex-col items-center gap-1.5">{primary}{secondary}</div>}
    </div>
  );
}
