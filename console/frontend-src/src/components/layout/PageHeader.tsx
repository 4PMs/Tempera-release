import type { ReactNode } from "react";
import { t } from "@/i18n";
import { Segmented, type SegmentOption } from "@/components/ui/segmented";

/** Width shared by every page body. The shell applies the page padding once. */
export const PAGE_BODY = "page-body mx-auto flex w-full max-w-[1440px] flex-col px-4 pb-8 pt-4 md:px-6";

/** Action row at the top of a page. There is no page heading: the active sidebar row already names the page. */
export function PageHeader({ actions }: { actions?: ReactNode }) {
  if (!actions) return null;
  return <div className="flex flex-wrap items-center justify-end gap-3">{actions}</div>;
}

/** How every list page counts its rows: "N개" when nothing is filtered out, "shown / total" when something is. */
export const listCount = (shown: number, total: number) => (shown === total ? t("{n}개", { n: total }) : `${shown} / ${total}`);

/** Search box width every list page uses. */
export const SEARCH_WIDTH = 260;

/**
 * The row under a list page's top: the view filter on the left, then search and selects, the count, and the main action at the far right.
 * A filter is a Segmented control, never a tab bar: tabs switch between views, filters narrow one list. A filter with a single option is not shown.
 */
/** "N개" next to a filter whose first segment already reads "전체 N" says the same number twice; only a narrowed count ("3 / 7") adds something. */
const repeatsFilterTotal = (count: ReactNode, filter?: { options: SegmentOption<string>[] }) => typeof count === "string" && !/[/–]/.test(count) && Boolean(filter?.options.some((option) => option.count != null));

export function Toolbar<T extends string>({ filter, children, count, actions }: {
  filter?: { label: string; value: T; onChange: (value: T) => void; options: SegmentOption<T>[] };
  children?: ReactNode; count?: ReactNode; actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {filter && filter.options.length > 1 && <Segmented label={filter.label} value={filter.value} onChange={filter.onChange} options={filter.options} />}
      {children}
      {count != null && !repeatsFilterTotal(count, filter) && <span className="text-sm text-muted-foreground tabular-nums">{count}</span>}
      {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
    </div>
  );
}
