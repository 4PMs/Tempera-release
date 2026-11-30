import { useState, type ComponentProps, type ReactNode } from "react";
import { Check, ChevronLeft, ChevronRight, Copy } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { protocolColor } from "./packetPalette";

export function ActionButton({ className, quiet, ...props }: ComponentProps<"button"> & { quiet?: boolean }) {
  return <Button type="button" variant={quiet ? "ghost" : "outline"} size="sm" className={cn("h-8 px-2.5 text-xs", className)} {...props} />;
}

/** Toggle chip for filters: flat text when off, a solid pill when on. */
export function Chip({ active, className, children, count, ...props }: ComponentProps<"button"> & { active?: boolean; count?: number }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      className={cn("inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded-md border-0 px-2.5 text-xs font-medium shadow-none outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring", active ? "bg-foreground text-background" : "bg-transparent text-muted-foreground hover:bg-muted hover:text-foreground", className)}
      {...props}
    >
      {children}
      {count != null && <span className="text-xs font-normal tabular-nums opacity-60">{count.toLocaleString()}</span>}
    </button>
  );
}

export function ProtocolBadge({ protocol }: { protocol: string }) {
  return <Badge className="gap-1.5 font-mono"><i className="size-1.5 rounded-full" style={{ background: protocolColor(protocol) }} aria-hidden="true" />{protocol}</Badge>;
}

export function EmptyState({ icon, title, hint }: { icon?: ReactNode; title: string; hint?: string }) {
  return (
    <div className="flex flex-col items-center gap-2 px-4 py-16 text-center text-muted-foreground">
      {icon}
      <p className="m-0 text-sm font-medium text-foreground">{title}</p>
      {hint && <p className="m-0 max-w-md text-xs">{hint}</p>}
    </div>
  );
}

export function CopyButton({ text, label, iconOnly, className }: { text: string; label: string; iconOnly?: boolean; className?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard unavailable */ }
  };
  const Icon = copied ? Check : Copy;
  return (
    <ActionButton onClick={copy} aria-label={label} title={label} className={cn(iconOnly && "size-8 px-0", className)}>
      <Icon className="size-3.5" aria-hidden="true" />{!iconOnly && (copied ? t("복사됨") : label)}
    </ActionButton>
  );
}

export const PAGE_SIZES = [25, 50, 100];

/** Footer shared by every paged table: range summary, rows-per-page, previous / next. */
export function Pagination({ total, page, pageSize, onPage, onPageSize, compact }: { total: number; page: number; pageSize: number; onPage: (page: number) => void; onPageSize: (size: number) => void; compact?: boolean }) {
  if (compact && total <= pageSize) return null;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : page * pageSize + 1;
  const to = Math.min(total, (page + 1) * pageSize);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-2.5 text-xs text-muted-foreground">
      <span className="tabular-nums">{t("{total}개 중 {from}–{to}", { total: total.toLocaleString(), from: from.toLocaleString(), to: to.toLocaleString() })}</span>
      <div className="flex items-center gap-4">
        {!compact && <label className="flex items-center gap-2">{t("페이지당")}
          <Select aria-label={t("페이지당 행 수")} className="h-8 text-xs" value={pageSize} onChange={(event) => onPageSize(Number(event.target.value))}>
            {PAGE_SIZES.map((size) => <option key={size} value={size}>{size}</option>)}
          </Select>
        </label>}
        <span className="tabular-nums">{page + 1} / {pages}</span>
        <div className="flex gap-1.5">
          <Button variant="outline" size="icon" className="size-8" aria-label={t("이전 페이지")} disabled={page <= 0} onClick={() => onPage(page - 1)}><ChevronLeft /></Button>
          <Button variant="outline" size="icon" className="size-8" aria-label={t("다음 페이지")} disabled={page >= pages - 1} onClick={() => onPage(page + 1)}><ChevronRight /></Button>
        </div>
      </div>
    </div>
  );
}

export function usePaging<T>(rows: T[], initial = 50) {
  const [state, setState] = useState({ page: 0, size: initial });
  const pages = Math.max(1, Math.ceil(rows.length / state.size));
  const page = Math.min(state.page, pages - 1);
  return {
    rows: rows.slice(page * state.size, (page + 1) * state.size),
    page,
    size: state.size,
    total: rows.length,
    setPage: (next: number) => setState((current) => ({ ...current, page: next })),
    setSize: (size: number) => setState({ page: 0, size }),
  };
}
