import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** The one surface every data table sits in: a toolbar on top (search, counts), the table, then an optional footer (paging). */
export function TableCard({ toolbar, footer, children, className }: { toolbar?: ReactNode; footer?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cn("overflow-hidden rounded-lg border border-border bg-card", className)}>
      {toolbar && <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3 py-2">{toolbar}</div>}
      <div className="overflow-x-auto">{children}</div>
      {footer && <div className="flex items-center justify-end gap-3 border-t border-border px-3 py-2">{footer}</div>}
    </div>
  );
}
