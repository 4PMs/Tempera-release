import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** Nothing to show: one line of what is missing, and the action that fixes it when there is one. */
export function EmptyState({ children, action, className }: { children: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center gap-3 rounded-lg border border-dashed border-border px-4 py-10 text-center text-sm text-muted-foreground", className)}>
      <p className="m-0">{children}</p>
      {action}
    </div>
  );
}
