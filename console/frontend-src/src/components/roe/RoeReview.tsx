import { useRef, useState } from "react";
import { FileCheck2, Upload } from "lucide-react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Checkbox } from "@/components/ui/field";

/** One setting the page asks the customer to look at: what it is, what it holds now, and where in the source document it came from. */
export type ReviewItem = { id: string; label: string; value: string; quote?: string; go: () => void };

const FORMATS = "PDF, DOCX, XLSX, CSV, TXT, MD, JSON, YAML · 20MB";

/**
 * The source document and what was read from it, ordered by what needs a person: first what is still open (empty required values, readings the
 * extractor was unsure of), then what was taken over, each with the line it came from. The checkbox says "I looked at this"; the row opens the value.
 * Nothing is stored for the checkbox: it is a reading aid for this sitting.
 */
export function RoeReview({ fileName, analyzing, readonly, open, taken, onFile }: {
  fileName?: string; analyzing: boolean; readonly: boolean; open: ReviewItem[]; taken: ReviewItem[]; onFile: (file?: File) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [seen, setSeen] = useState<Set<string>>(new Set());
  const toggle = (id: string) => setSeen((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const pick = () => input.current?.click();
  const hasDocument = Boolean(fileName) || analyzing;
  const row = (item: ReviewItem, mode: "open" | "taken") => (
    <li key={item.id} className="grid grid-cols-[1.5rem_minmax(0,1fr)] items-start gap-x-2 border-t border-border px-3 py-2 first:border-t-0">
      {mode === "taken" && !readonly
        ? <span className="pt-0.5"><Checkbox checked={seen.has(item.id)} onChange={() => toggle(item.id)}><span className="sr-only">{`${t(item.label)} ${t("확인")}`}</span></Checkbox></span>
        : <span aria-hidden className={cn("pt-0.5 text-center text-xs font-semibold", mode === "open" ? "text-foreground" : "text-success")}>{mode === "open" ? "●" : "✓"}</span>}
      <button type="button" disabled={readonly} onClick={item.go} className={cn("grid min-w-0 grid-cols-[7.5rem_minmax(0,1fr)] items-baseline gap-x-3 rounded-md border-0 bg-transparent p-0 text-left text-sm shadow-none", !readonly && "hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring", seen.has(item.id) && "text-muted-foreground")}>
        <span className="font-medium">{t(item.label)}</span>
        <span className="min-w-0">
          <span className={cn("block break-words", !item.value && "text-muted-foreground")}>{item.value || t("비어 있음")}</span>
          {item.quote && <span title={item.quote} className="block truncate text-xs text-muted-foreground">“{item.quote}”</span>}
        </span>
      </button>
    </li>
  );
  const legend = "m-0 px-3 pb-1 pt-3 text-xs font-medium text-muted-foreground";
  return (
    <section id="roe-section-document" aria-label={t("원본 문서")} className="scroll-mt-4 rounded-lg border border-border bg-card">
      <input ref={input} type="file" className="hidden" accept=".pdf,.docx,.xlsx,.csv,.txt,.md,.json,.yaml,.yml" onChange={(event) => { onFile(event.target.files?.[0]); event.target.value = ""; }} />
      {hasDocument ? (
        <header className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2.5">
          <FileCheck2 className="size-4 shrink-0 text-muted-foreground" aria-hidden />
          <span className="min-w-0 flex-1 truncate text-sm font-medium">{analyzing ? t("문서 분석 중…") : fileName}</span>
          {!analyzing && <span role="status" className="text-xs text-muted-foreground">{open.length > 0 ? t("{n}개 채움 · {m}개 확인 필요", { n: taken.length + open.filter((item) => item.quote).length, m: open.length }) : t("{n}개 채움", { n: taken.length })}</span>}
          {!readonly && !analyzing && <button type="button" onClick={pick} className="rounded-md border-0 bg-transparent px-1.5 py-0.5 text-xs text-muted-foreground shadow-none underline-offset-2 hover:text-foreground hover:underline">{t("문서 바꾸기")}</button>}
        </header>
      ) : (
        <button type="button" disabled={readonly} onClick={pick} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); onFile(event.dataTransfer.files[0]); }} className="flex w-full items-center gap-3 rounded-lg border border-dashed border-border bg-transparent px-3 py-3 text-left shadow-none hover:border-primary/50 disabled:opacity-60">
          <span className="grid size-8 place-items-center rounded-md bg-secondary text-muted-foreground"><Upload className="size-4" aria-hidden /></span>
          <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{t("정책 문서 올리기")}</span><span className="block text-xs text-muted-foreground">{FORMATS}</span></span>
        </button>
      )}
      {open.length > 0 && <div className="border-t border-border"><h4 className={legend}>{t("확인할 것")}</h4><ul className="m-0 list-none p-0 pb-1">{open.map((item) => row(item, "open"))}</ul></div>}
      {taken.length > 0 && <div className="border-t border-border"><h4 className={legend}>{t("문서에서 가져온 값")}</h4><ul className="m-0 list-none p-0 pb-1">{taken.map((item) => row(item, "taken"))}</ul></div>}
    </section>
  );
}
