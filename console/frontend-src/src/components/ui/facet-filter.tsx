import { Check, ChevronDown, X } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Popover } from "./popover";
import { Button } from "./button";
import { TONE_DOT, type Tone } from "./badge";

export type FacetOption = { value: string; label: string; count: number; tone?: Tone };

/**
 * Multi-select filter trigger + popover checklist, counts on the right.
 * A quiet outlined trigger that turns tinted once something is picked: the value
 * itself for one choice, a count pill for several. The popover lists checkable
 * options (with a tone dot where they have one) and a "clear" row.
 */
export function FacetFilter({
  label, options, selected, onChange,
}: {
  label: string;
  options: FacetOption[];
  selected: Set<string>;
  onChange: (next: Set<string>) => void;
}) {
  const toggle = (value: string) => {
    const next = new Set(selected);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    onChange(next);
  };
  const selectedOptions = options.filter((option) => selected.has(option.value));
  return (
    <Popover
      align="start"
      className="min-w-52 p-1"
      trigger={({ toggle: open, open: isOpen }) => (
        <Button
          variant="outline"
          size="sm"
          onClick={open}
          aria-expanded={isOpen}
          className={cn(
            "h-8 gap-1.5 px-2.5 text-xs font-medium shadow-none",
            selected.size > 0 ? "border-primary/40 bg-primary/5 text-foreground hover:bg-primary/10" : "bg-card text-muted-foreground hover:text-foreground",
          )}
        >
          {label}
          {selectedOptions.length === 1 && (
            <>
              <span className="h-3.5 w-px shrink-0 bg-border" aria-hidden="true" />
              <span className="flex items-center gap-1.5 font-semibold">
                {selectedOptions[0].tone && <i className={cn("size-1.5 rounded-full", TONE_DOT[selectedOptions[0].tone])} aria-hidden="true" />}
                {selectedOptions[0].label}
              </span>
            </>
          )}
          {selected.size > 1 && <span className="inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-2xs font-semibold tabular-nums text-primary-foreground" aria-label={t("{n}개 선택", { n: selected.size })}>{selected.size}</span>}
          <ChevronDown className={cn("size-3.5 opacity-60 transition-transform", isOpen && "rotate-180")} aria-hidden="true" />
        </Button>
      )}
    >
      {(close) => (
        <div role="listbox" aria-label={label}>
          {options.map((option) => {
            const active = selected.has(option.value);
            return (
              <button
                key={option.value}
                type="button"
                role="option"
                aria-selected={active}
                onClick={() => toggle(option.value)}
                className="flex h-8 w-full items-center gap-2 rounded-md border-0 bg-transparent px-2 text-left text-sm font-normal shadow-none hover:bg-accent"
              >
                <span className={cn(
                  "flex size-3.5 shrink-0 items-center justify-center rounded-sm border transition-colors",
                  active ? "border-primary bg-primary text-primary-foreground" : "border-border",
                )}>
                  {active && <Check className="size-2.5" strokeWidth={3} />}
                </span>
                {option.tone && <i className={cn("size-1.5 shrink-0 rounded-full", TONE_DOT[option.tone])} aria-hidden="true" />}
                <span className="flex-1 truncate">{option.label}</span>
                <span className="text-xs tabular-nums text-muted-foreground">{option.count}</span>
              </button>
            );
          })}
          {selected.size > 0 && (
            <>
              <div role="separator" className="-mx-1 my-1 h-px bg-border" />
              <button
                type="button"
                onClick={() => { onChange(new Set()); close(); }}
                className="flex h-8 w-full items-center justify-center gap-1.5 rounded-md border-0 bg-transparent text-xs font-normal text-muted-foreground shadow-none hover:bg-accent hover:text-foreground"
              >
                <X className="size-3" />
                {t("필터 해제")}
              </button>
            </>
          )}
        </div>
      )}
    </Popover>
  );
}
