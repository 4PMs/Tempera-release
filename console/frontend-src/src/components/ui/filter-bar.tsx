import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/utils";

/** Shared filter/control surface so pages use one visual rhythm. */
export function FilterBar({ children, className, ...props }: HTMLAttributes<HTMLDivElement> & { children: ReactNode }) {
  return <div {...props} className={cn("flex min-h-11 flex-wrap items-center gap-2 rounded-lg border border-border/80 bg-card/70 p-1.5", className)}>{children}</div>;
}
