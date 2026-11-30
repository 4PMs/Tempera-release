import { forwardRef, useEffect, useImperativeHandle, useRef, useState, type ReactNode } from "react";
import { t } from "@/i18n";
import { Button } from "../ui/button";
import reportCss from "../../styles/report-doc.css?inline";

/** A4 with the margins of the printout, and the page number the PDF viewer shows. */
const PAGE_CSS = `@page { size: A4; margin: 16mm 14mm 18mm; @bottom-center { content: counter(page) " / " counter(pages); font: 8pt sans-serif; color: #6b7280; } }`;
const A4_WIDTH_PX = 794;
const DEBOUNCE_MS = 600;

export type PagedHandle = { scrollTo: (id: string) => void };

/**
 * The report cut into A4 pages, one bordered sheet each, like the PDF viewer of SysReptor. The document is rendered once out of sight, then
 * Paged.js lays its pages out (it is loaded only when a preview is opened). Only this box scrolls; the sheets shrink to fit its width.
 * While a new layout is being made the old pages stay, and if Paged.js fails the document is shown as one sheet.
 */
export const PagedPreview = forwardRef<PagedHandle, { children: ReactNode; signature: string }>(function PagedPreview({ children, signature }, ref) {
  const source = useRef<HTMLDivElement>(null);
  const pages = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const [busy, setBusy] = useState(true);
  const [failed, setFailed] = useState(false);
  const [total, setTotal] = useState(0);
  const [current, setCurrent] = useState(1);
  const [fitted, setFitted] = useState(1);
  // The reader's own zoom; null follows the width of the pane.
  const [chosen, setChosen] = useState<number | null>(null);
  const zoom = chosen ?? fitted;
  const step = (delta: number) => setChosen(Math.min(1.6, Math.max(0.3, Math.round((zoom + delta) * 10) / 10)));

  useImperativeHandle(ref, () => ({
    scrollTo: (id: string) => {
      const target = box.current?.querySelector(`#${CSS.escape(id)}`);
      if (box.current && target) box.current.scrollTo({ top: target.getBoundingClientRect().top - box.current.getBoundingClientRect().top + box.current.scrollTop - 16 });
    },
  }), []);

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const fit = () => setFitted(Math.min(1, Math.max(0.3, (element.clientWidth - 32) / A4_WIDTH_PX)));
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    let cancelled = false;
    setBusy(true);
    const timer = window.setTimeout(async () => {
      const holder = document.createElement("div");
      holder.style.cssText = `position:fixed;left:-100000px;top:0;width:${A4_WIDTH_PX}px;visibility:hidden`;
      document.body.appendChild(holder);
      const before = new Set(document.head.querySelectorAll("style[data-pagedjs-inserted-styles]"));
      try {
        const { Previewer } = await import("pagedjs");
        const flow = await new Previewer().preview(source.current?.innerHTML ?? "", [{ "report-doc.css": reportCss + PAGE_CSS }], holder);
        if (cancelled) return;
        pages.current?.replaceChildren(...Array.from(holder.childNodes));
        // Each layout adds its own copy of the page styles; the ones the new pages replaced are no longer needed.
        before.forEach((style) => style.remove());
        setTotal(flow.total ?? pages.current?.querySelectorAll(".pagedjs_page").length ?? 0);
        setFailed(false);
      } catch {
        if (!cancelled) setFailed(true);
      } finally {
        holder.remove();
        if (!cancelled) setBusy(false);
      }
    }, DEBOUNCE_MS);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [signature]);

  const track = () => {
    const element = box.current;
    if (!element) return;
    const top = element.getBoundingClientRect().top + element.clientHeight / 3;
    const list = Array.from(element.querySelectorAll(".pagedjs_page"));
    const at = list.findIndex((page) => page.getBoundingClientRect().bottom > top);
    setCurrent(at < 0 ? list.length : at + 1);
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-9 shrink-0 items-center gap-1 border-b border-border bg-background px-3 text-xs tabular-nums text-muted-foreground" role="status">
        <span className="mr-auto">{failed || !total ? "" : busy ? t("페이지 구성 중…") : `${Math.min(current, total)} / ${total}`}</span>
        <Button type="button" variant="ghost" size="icon" className="size-7 text-base" aria-label={t("축소")} onClick={() => step(-0.1)}>−</Button>
        <span className="w-10 text-center">{Math.round(zoom * 100)}%</span>
        <Button type="button" variant="ghost" size="icon" className="size-7 text-base" aria-label={t("확대")} onClick={() => step(0.1)}>+</Button>
        <Button type="button" variant="ghost" size="sm" className="h-7 px-2 text-xs" disabled={chosen === null} onClick={() => setChosen(null)}>{t("폭에 맞춤")}</Button>
      </div>
      <div className="relative min-h-0 flex-1">
      <div ref={source} hidden>{children}</div>
      <div ref={box} onScroll={track} className="absolute inset-0 overflow-auto bg-muted py-4" aria-label={t("미리보기")} aria-busy={busy}>
        {failed
          ? <div className="mx-auto max-w-[860px] rounded-md border border-border bg-white px-10 py-8 shadow-sm">{children}</div>
          : <div ref={pages} className="paged-pages" style={{ zoom }} />}
        {!failed && !total && <p className="m-0 py-10 text-center text-sm text-muted-foreground">{t("페이지 구성 중…")}</p>}
      </div>
      </div>
    </div>
  );
});
