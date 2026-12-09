// The console's one table, to the Logpresso Table spec: a root with radius 8 and a 1px border, a quiet header, rows of 36px that only highlight on hover or selection.
// `stripeRows` and `headType` are accepted for the pages that still pass them and are ignored: the spec has no stripes.
import * as React from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronRight } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Checkbox } from "../shadcn/checkbox";

type Ctx = { expansion: boolean; selection: boolean; inExpansion: boolean };
const TableCtx = React.createContext<Ctx>({ expansion: false, selection: false, inExpansion: false });
const HeadCtx = React.createContext<{ selection?: "all" | "some" | "none"; onToggleAll?: (event: unknown) => void }>({});

type TableProps = Omit<React.ComponentProps<"table">, "onChange"> & {
  stripeRows?: boolean;
  headType?: string;
  rowExpansion?: "single" | "multi";
  rowSelection?: "all" | "some" | "none";
  onRequestToggleAllRows?: (event: unknown) => void;
};

function Table({ stripeRows: _stripeRows, headType: _headType, rowExpansion, rowSelection, onRequestToggleAllRows, className, children, ...props }: TableProps) {
  const ctx = React.useMemo(() => ({ expansion: Boolean(rowExpansion), selection: rowSelection != null, inExpansion: false }), [rowExpansion, rowSelection]);
  const head = React.useMemo(() => ({ selection: rowSelection, onToggleAll: onRequestToggleAllRows }), [rowSelection, onRequestToggleAllRows]);
  return (
    <TableCtx.Provider value={ctx}>
      <HeadCtx.Provider value={head}>
        <div className="table-scroll-cue w-full overflow-x-auto rounded-lg border border-border">
          <table className={cn("w-full border-collapse text-sm", className)} {...props}>{children}</table>
        </div>
      </HeadCtx.Provider>
    </TableCtx.Provider>
  );
}

function Head({ children, className, ...props }: React.ComponentProps<"thead">) {
  const ctx = React.useContext(TableCtx);
  const head = React.useContext(HeadCtx);
  return (
    <thead className={cn("bg-muted/40", className)} {...props}>
      <tr className="border-b border-border">
        {ctx.expansion && <th className="w-8 px-0" aria-hidden />}
        {ctx.selection && (
          <th className="w-9 px-3">
            <Checkbox checked={head.selection === "all" ? true : head.selection === "some" ? "indeterminate" : false} onCheckedChange={() => head.onToggleAll?.({})} aria-label="전체 선택" />
          </th>
        )}
        {children}
      </tr>
    </thead>
  );
}

type HeadCellProps = Omit<React.ComponentProps<"th">, "onClick"> & {
  align?: "left" | "right" | "center";
  width?: number | string;
  /** A sortable column: which key it sorts by, how it is sorted now, and what pressing it does. */
  sortKey?: string;
  sortDir?: "asc" | "desc" | "none";
  onSort?: (event: React.SyntheticEvent, data: { sortKey?: string }) => void;
};

function HeadCell({ align, width, className, style, sortKey, sortDir = "none", onSort, children, ...props }: HeadCellProps) {
  const Icon = sortDir === "asc" ? ArrowUp : sortDir === "desc" ? ArrowDown : ArrowUpDown;
  return (
    <th
      className={cn("h-9 whitespace-nowrap px-3 py-1.5 text-left align-middle text-xs font-medium text-muted-foreground", align === "right" && "text-right", align === "center" && "text-center", className)}
      style={{ width, ...style }}
      aria-sort={onSort ? (sortDir === "asc" ? "ascending" : sortDir === "desc" ? "descending" : "none") : undefined}
      {...props}
    >
      {onSort ? (
        <button type="button" onClick={(event) => onSort(event, { sortKey })} className={cn("inline-flex items-center gap-1 border-0 bg-transparent p-0 text-inherit shadow-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring", align === "right" && "flex-row-reverse")}>
          {children}<Icon className={cn("size-3", sortDir === "none" && "opacity-50")} aria-hidden />
        </button>
      ) : children}
    </th>
  );
}

function Body({ className, ...props }: React.ComponentProps<"tbody">) {
  return <tbody className={className} {...props} />;
}

type RowProps = Omit<React.ComponentProps<"tr">, "onClick"> & {
  data?: unknown;
  selected?: boolean;
  disabled?: boolean;
  /** The row cannot be chosen (its checkbox is off) but it can still be opened. */
  selectDisabled?: boolean;
  expansionRow?: React.ReactNode;
  onClick?: (event: React.SyntheticEvent) => void;
  onRequestToggle?: (event: unknown, data?: unknown) => void;
};

function Row({ data, selected, disabled, selectDisabled, expansionRow, onClick, onRequestToggle, className, children, ...props }: RowProps) {
  const ctx = React.useContext(TableCtx);
  const [open, setOpen] = React.useState(false);
  const lead = ctx.expansion || ctx.selection;
  if (ctx.inExpansion) {
    return <tr className={cn("border-b border-border/60 bg-muted/20", className)} {...props}>{lead && <td aria-hidden />}{children}</tr>;
  }
  const clickable = Boolean(onClick) && !disabled;
  return (
    <>
      <tr
        className={cn("border-b border-border/60 transition-colors last:border-0", clickable && "cursor-pointer hover:bg-accent/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring", selected && "bg-accent/60", disabled && "opacity-50", className)}
        aria-selected={selected || undefined}
        tabIndex={clickable ? 0 : undefined}
        onClick={clickable ? onClick : undefined}
        onKeyDown={clickable ? (event) => { if (event.key === "Enter" && event.target === event.currentTarget) onClick?.(event); } : undefined}
        {...props}
      >
        {ctx.expansion && (
          <td className="w-8 px-0 text-center">
            {expansionRow != null && (
              <button type="button" aria-expanded={open} aria-label={open ? "접기" : "펼치기"} onClick={(event) => { event.stopPropagation(); setOpen((value) => !value); }} className="inline-flex size-6 items-center justify-center rounded-md border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
                <ChevronRight className={cn("size-4 transition-transform", open && "rotate-90")} aria-hidden />
              </button>
            )}
          </td>
        )}
        {ctx.selection && (
          <td className="w-9 px-3" onClick={(event) => event.stopPropagation()}>
            <Checkbox checked={Boolean(selected)} onCheckedChange={() => onRequestToggle?.({}, data)} disabled={disabled || selectDisabled} aria-label="행 선택" />
          </td>
        )}
        {children}
      </tr>
      {open && expansionRow != null && <TableCtx.Provider value={{ ...ctx, inExpansion: true }}>{expansionRow}</TableCtx.Provider>}
    </>
  );
}

function Cell({ align, truncate, className, ...props }: React.ComponentProps<"td"> & { align?: "left" | "right" | "center"; truncate?: boolean }) {
  return <td className={cn("h-9 px-3 py-1.5 align-middle", truncate && "max-w-0 truncate", align === "right" && "text-right", align === "center" && "text-center", className)} {...props} />;
}

Table.Head = Head;
Table.HeadCell = HeadCell;
Table.Body = Body;
Table.Row = Row;
Table.Cell = Cell;
export { Table };
