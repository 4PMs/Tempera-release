import { Popover } from "radix-ui";
import { ListFilter } from "@/components/ui/icons";
import type { FacetOption } from "@/components/ui/facet-select";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";

export type FilterGroup = { title: string; options: FacetOption[]; selected: Set<string>; onChange: (next: Set<string>) => void };

/**
 * The filters used less often, behind one button so the toolbar stays one line at any width. The button says how many values are chosen inside,
 * so a filter in force is never out of sight. Each group is a list of checkboxes with how many alerts each value holds.
 */
export function MoreFilters({ groups }: { groups: FilterGroup[] }) {
  const shown = groups.filter((group) => group.options.length > 0);
  const active = shown.reduce((sum, group) => sum + group.selected.size, 0);
  const toggle = (group: FilterGroup, value: string) => {
    const next = new Set(group.selected);
    if (!next.delete(value)) next.add(value);
    group.onChange(next);
  };
  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button type="button" className={cn("inline-flex h-[30px] shrink-0 items-center gap-1.5 rounded-lg border bg-background px-2.5 text-sm font-normal shadow-none hover:bg-accent", active > 0 ? "border-primary text-foreground" : "border-input text-muted-foreground")}>
          <ListFilter className="size-4" aria-hidden />{t("필터")}{active > 0 && <span className="tabular-nums text-primary">{active}</span>}
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="start" sideOffset={6} className="z-50 max-h-[min(28rem,70vh)] w-72 overflow-y-auto rounded-lg border border-border bg-popover p-1.5 shadow-lg outline-none">
          {shown.map((group) => (
            <div key={group.title} className="py-1 first:pt-0 last:pb-0">
              <div className="px-2 pb-1 pt-1.5 text-xs text-muted-foreground">{group.title}</div>
              {group.options.map((option) => (
                <label key={option.value} title={option.title} className="flex h-8 cursor-pointer items-center gap-2 rounded-md px-2 text-sm hover:bg-accent">
                  <input type="checkbox" checked={group.selected.has(option.value)} onChange={() => toggle(group, option.value)} className="size-4 shrink-0 accent-[var(--primary)]" />
                  <span className="min-w-0 flex-1 truncate">{option.label}</span>
                  {option.count != null && <span className="shrink-0 tabular-nums text-xs text-muted-foreground">{option.count}</span>}
                </label>
              ))}
            </div>
          ))}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
