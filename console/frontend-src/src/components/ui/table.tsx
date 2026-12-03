import * as React from "react";
import { ArrowDown, ArrowUp, ArrowUpDown } from "@/components/ui/icons";
import { cn } from "@/lib/utils";

/** One table recipe for the whole console: quiet header, hairline rows, hover highlight. */
function Table({ className, ...props }: React.ComponentProps<"table">) {
  return <table className={cn("w-full border-collapse text-sm", className)} {...props} />;
}

function TableHeader({ className, ...props }: React.ComponentProps<"thead">) {
  return <thead className={cn("bg-muted/40", className)} {...props} />;
}

function TableBody({ className, ...props }: React.ComponentProps<"tbody">) {
  return <tbody className={cn(className)} {...props} />;
}

function TableRow({ className, ...props }: React.ComponentProps<"tr">) {
  return <tr className={cn("border-b border-border/60 transition-colors last:border-0 hover:bg-accent/40 [thead_&]:border-border [thead_&]:hover:bg-transparent", className)} {...props} />;
}

function TableHead({ className, ...props }: React.ComponentProps<"th">) {
  return <th className={cn("whitespace-nowrap px-3 py-2 text-left align-middle text-xs font-medium normal-case tracking-normal text-muted-foreground", className)} {...props} />;
}

function TableCell({ className, ...props }: React.ComponentProps<"td">) {
  return <td className={cn("px-3 py-2.5 align-middle", className)} {...props} />;
}

type SortDirection = "asc" | "desc" | null;

/** Column header that toggles sorting. The parent owns the sort state. */
function SortableHead({ direction, onSort, children, className, ...props }: Omit<React.ComponentProps<"th">, "onClick"> & { direction: SortDirection; onSort: () => void }) {
  const Icon = direction === "asc" ? ArrowUp : direction === "desc" ? ArrowDown : ArrowUpDown;
  return (
    <TableHead className={className} aria-sort={direction === "asc" ? "ascending" : direction === "desc" ? "descending" : "none"} {...props}>
      <button type="button" onClick={onSort} className="inline-flex items-center gap-1 border-0 bg-transparent p-0 text-inherit shadow-none hover:text-foreground">
        {children}
        <Icon className="size-3 opacity-70" />
      </button>
    </TableHead>
  );
}

export { Table, TableHeader, TableBody, TableRow, TableHead, TableCell, SortableHead };
