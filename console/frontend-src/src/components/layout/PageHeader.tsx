import type { ReactNode } from "react";

/** Width shared by every page body. The shell applies the page padding once. */
export const PAGE_BODY = "page-body mx-auto flex w-full max-w-[1440px] flex-col px-4 pb-8 pt-4 md:px-6";

/** Action row at the top of a page. There is no page heading: the active sidebar row already names the page. */
export function PageHeader({ actions }: { actions?: ReactNode }) {
  if (!actions) return null;
  return <div className="flex flex-wrap items-center justify-end gap-3">{actions}</div>;
}
