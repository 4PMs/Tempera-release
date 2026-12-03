import { t } from "@/i18n";
import { useMemo, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Input } from "@/components/ui/input";

export type PickerOption = { id: string; label: string; hint?: string };

type Props = {
  options: PickerOption[];
  selected: string[];
  onChange: (selected: string[]) => void;
  ariaLabel: string;
  /** Show the search box; worth it once the list stops fitting on screen. */
  searchable?: boolean;
  searchPlaceholder?: string;
  emptyText?: string;
  className?: string;
  /** Tailwind max-height class for the scrolling list. */
  listClassName?: string;
  /** Extra control placed before the search box (e.g. a filter select). */
  leading?: ReactNode;
};

/** Multi-select list with optional search and select-all for whatever the search currently shows. */
export function ChecklistPicker({ options, selected, onChange, ariaLabel, searchable = false, searchPlaceholder = t("검색"), emptyText = t("항목이 없습니다."), className, listClassName = "max-h-44", leading }: Props) {
  const [query, setQuery] = useState("");
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? options.filter((option) => `${option.id} ${option.label} ${option.hint ?? ""}`.toLowerCase().includes(q)) : options;
  }, [options, query]);
  const picked = new Set(selected);
  const allVisible = visible.length > 0 && visible.every((option) => picked.has(option.id));

  const toggle = (id: string) => onChange(picked.has(id) ? selected.filter((item) => item !== id) : [...selected, id]);
  const toggleVisible = () => {
    if (allVisible) onChange(selected.filter((id) => !visible.some((option) => option.id === id)));
    else onChange([...selected, ...visible.filter((option) => !picked.has(option.id)).map((option) => option.id)]);
  };

  return (
    <div className={cn("flex flex-col gap-2 rounded-md border border-border bg-card p-2", className)} role="group" aria-label={ariaLabel}>
      <div className="flex items-center gap-2">
        {leading}
        {searchable && <Input className="h-8 flex-1" aria-label={`${ariaLabel} ${t("검색")}`} placeholder={searchPlaceholder} value={query} onChange={(event) => setQuery(event.target.value)} />}
        <span className="ml-auto whitespace-nowrap text-xs text-muted-foreground">{t("{n}개 선택", { n: selected.length })}</span>
        {visible.length > 1 && (
          <button type="button" className="whitespace-nowrap rounded border-0 bg-transparent px-1.5 py-1 text-xs text-primary shadow-none hover:underline" onClick={toggleVisible}>
            {allVisible ? t("선택 해제") : query ? t("검색 결과 선택") : t("전체 선택")}
          </button>
        )}
      </div>
      <ul className={cn("m-0 list-none overflow-y-auto p-0", listClassName)}>
        {visible.map((option) => (
          <li key={option.id}>
            <label className={cn("flex cursor-pointer items-start gap-3 rounded-md px-2 py-2 text-sm hover:bg-accent/60", picked.has(option.id) && "bg-accent/40")}>
              <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-[var(--primary)]" checked={picked.has(option.id)} onChange={() => toggle(option.id)} />
              <span className="min-w-0">
                <span className="block truncate">{option.label}</span>
                {option.hint && <span className="block truncate text-xs text-muted-foreground">{option.hint}</span>}
              </span>
            </label>
          </li>
        ))}
        {visible.length === 0 && <li className="px-2 py-4 text-center text-xs text-muted-foreground">{options.length ? t("검색 결과가 없습니다.") : emptyText}</li>}
      </ul>
    </div>
  );
}
