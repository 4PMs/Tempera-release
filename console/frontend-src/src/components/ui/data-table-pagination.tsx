import type { Table } from "@tanstack/react-table";
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/shadcn/select";

/**
 * The footer of shadcn's data table (dashboard-01): rows selected of rows, rows per page, page x of y, and first / previous / next / last.
 * Works on any TanStack table whose pagination state is controlled by it.
 */
export function DataTablePagination<T>({ table, total }: { table: Table<T>; total: number }) {
  const { pageIndex, pageSize } = table.getState().pagination;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-1">
      <div className="text-sm tabular-nums text-muted-foreground">{table.getFilteredSelectedRowModel().rows.length} / {total}</div>
      <div className="flex items-center gap-6">
        <div className="hidden items-center gap-2 lg:flex">
          <span className="text-sm font-medium">{t("페이지당 행")}</span>
          <Select value={`${pageSize}`} onValueChange={(value) => table.setPageSize(Number(value))}>
            <SelectTrigger size="sm" className="w-20" aria-label={t("페이지당 행")}><SelectValue /></SelectTrigger>
            <SelectContent side="top">{[10, 25, 50, 100].map((size) => <SelectItem key={size} value={`${size}`}>{size}</SelectItem>)}</SelectContent>
          </Select>
        </div>
        <div className="text-sm font-medium tabular-nums">{pageIndex + 1} / {Math.max(1, table.getPageCount())}</div>
        <div className="flex items-center gap-1.5">
          <Button variant="outline" size="icon" className="hidden size-8 lg:flex" aria-label={t("처음")} onClick={() => table.setPageIndex(0)} disabled={!table.getCanPreviousPage()}><ChevronsLeft /></Button>
          <Button variant="outline" size="icon" className="size-8" aria-label={t("이전")} onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}><ChevronLeft /></Button>
          <Button variant="outline" size="icon" className="size-8" aria-label={t("다음")} onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}><ChevronRight /></Button>
          <Button variant="outline" size="icon" className="hidden size-8 lg:flex" aria-label={t("끝")} onClick={() => table.setPageIndex(table.getPageCount() - 1)} disabled={!table.getCanNextPage()}><ChevronsRight /></Button>
        </div>
      </div>
    </div>
  );
}
