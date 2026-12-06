import { useState, type KeyboardEvent } from "react";
import { Plus, X } from "lucide-react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";

/**
 * A list typed as chips: Enter or a comma makes a chip, a pasted list splits into chips, Backspace on an empty box takes the last one back.
 * Read-only it is only the chips (or a dash), so an approved list reads as a list. `suggestions` are one-click chips for the usual values.
 */
const chip = (prose?: boolean) => cn("inline-flex max-w-full items-center rounded-md bg-secondary px-2 text-xs", prose ? "min-h-6 py-0.5 text-sm [overflow-wrap:anywhere]" : "h-6 font-mono");

export function ChipInput({ value, onChange, placeholder, disabled, suggestions = [], transform, prose, id, "aria-label": ariaLabel, className }: {
  value: string[]; onChange: (next: string[]) => void; placeholder?: string; disabled?: boolean; suggestions?: string[];
  transform?: (item: string) => string;
  /** Each item is a sentence, not a token: a comma stays inside it (only Enter or a new line ends an item) and the chip wraps. */
  prose?: boolean;
  id?: string; "aria-label"?: string; className?: string;
}) {
  const [draft, setDraft] = useState("");
  const split = prose ? /\n/ : /[\n,;]/;
  const clean = (raw: string) => raw.split(split).map((item) => item.trim()).filter(Boolean).map((item) => (transform ? transform(item) : item));
  const add = (raw: string) => {
    const next = [...value];
    for (const item of clean(raw)) if (!next.includes(item)) next.push(item);
    if (next.length !== value.length) onChange(next);
    setDraft("");
  };
  const remove = (item: string) => onChange(value.filter((entry) => entry !== item));
  const onKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter" || (event.key === "," && !prose)) { event.preventDefault(); add(draft); }
    else if (event.key === "Backspace" && draft === "" && value.length > 0) remove(value[value.length - 1]);
  };

  if (disabled) {
    return value.length === 0
      ? <span className="inline-flex h-7 items-center text-sm text-muted-foreground">—</span>
      : <ul className={cn("m-0 flex list-none flex-wrap gap-1.5 p-0", className)}>{value.map((item) => <li key={item} className={chip(prose)}>{item}</li>)}</ul>;
  }
  const open = suggestions.filter((item) => !value.includes(item));
  return (
    <div className={cn("flex min-h-[30px] flex-wrap items-center gap-1.5 rounded-lg border border-border bg-card px-1.5 py-1 focus-within:ring-2 focus-within:ring-ring", className)}>
      {value.map((item) => (
        <span key={item} className={cn(chip(prose), "gap-0.5 pr-0.5")}>
          {item}
          <button type="button" aria-label={`${item} ${t("삭제")}`} onClick={() => remove(item)} className="inline-grid size-5 place-items-center rounded border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-accent hover:text-foreground"><X className="size-3" aria-hidden /></button>
        </span>
      ))}
      <input id={id} aria-label={ariaLabel} value={draft} placeholder={value.length === 0 ? placeholder : t("추가")} spellCheck={false}
        onChange={(event) => { if (split.test(event.target.value)) add(event.target.value); else setDraft(event.target.value); }}
        onKeyDown={onKey} onBlur={() => { if (draft.trim()) add(draft); }}
        className="h-6 min-w-14 flex-1 border-0 bg-transparent p-0 px-1 text-sm shadow-none outline-none placeholder:text-muted-foreground" />
      {open.map((item) => (
        <button key={item} type="button" onClick={() => onChange([...value, item])} className="inline-flex h-6 items-center gap-0.5 rounded-md border border-dashed border-border bg-transparent px-1.5 font-mono text-xs text-muted-foreground shadow-none hover:border-foreground/40 hover:text-foreground"><Plus className="size-3" aria-hidden />{item}</button>
      ))}
    </div>
  );
}
