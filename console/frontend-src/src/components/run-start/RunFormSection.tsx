import type { ReactNode } from "react";
import { Check, ChevronDown, ChevronRight } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";

/** The shared Run launch card, independent of the environment adapter. */
export function RunFormSection({ id, title, step, done, need, status, tone, open, onToggle, showErrors = true, children }: { id: string; title: string; step?: number; done?: boolean; need?: "required" | "optional"; status?: ReactNode; tone?: "attention"; open: boolean; onToggle?: () => void; showErrors?: boolean; children: ReactNode }) {
  const missing = need === "required" && !done && showErrors;
  const header = <>
    {step != null && <span aria-hidden className={cn("grid size-5 shrink-0 place-items-center rounded-full border text-xs tabular-nums", done ? "border-transparent bg-muted text-foreground" : missing ? "border-destructive text-destructive" : "border-border text-muted-foreground")}>{done ? <Check className="size-3" /> : step}</span>}
    <h2 id={`${id}-title`} className="m-0 text-sm font-medium">{title}</h2>
    {need && <span className={cn("text-xs", missing ? "font-medium text-destructive" : "text-muted-foreground")}>{need === "required" ? t("필수") : t("선택")}</span>}
    <span className={cn("ml-auto min-w-0 truncate text-sm", tone === "attention" ? "font-medium" : "text-muted-foreground")}>{status}</span>
    {onToggle && (open ? <ChevronDown className="size-4 shrink-0 text-muted-foreground" aria-hidden /> : <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />)}
  </>;
  return <section id={id} aria-labelledby={`${id}-title`} className={cn("scroll-mt-4 rounded-lg border bg-card", missing ? "border-destructive/40" : "border-border")}>
    {onToggle ? <button type="button" aria-expanded={open} onClick={onToggle} className="flex w-full items-center gap-3 rounded-lg border-0 bg-transparent px-4 py-3 text-left shadow-none">{header}</button>
      : <div className="flex items-center gap-3 px-4 py-3">{header}</div>}
    {open && <div className="flex flex-col gap-4 border-t border-border px-4 py-4">{children}</div>}
  </section>;
}
