import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * The control row at the top of a page body (search, facets, view switches), as in a search bar: flat, one line, and stuck under
 * the header while the page scrolls. It bleeds over PAGE_BODY's padding so content never shows at its sides.
 */
export function PageToolbar({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn("sticky top-0 z-20 -mx-4 -mt-4 flex min-h-12 flex-wrap items-center gap-2 border-b border-border bg-background/95 px-4 py-2 backdrop-blur md:-mx-6 md:px-6", className)}>
      {children}
    </div>
  );
}
