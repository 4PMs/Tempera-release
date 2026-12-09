import { useMemo, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Check, ChevronsUpDown } from "@/components/ui/icons";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/shadcn/popover";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandSeparator } from "@/components/ui/command";
import { ALL_ENVIRONMENTS, useEnvironment } from "../../app/environment";

/**
 * Which target environment the console is looking at, as shadcn's combobox: a button with the name, and a panel with a quiet search row (an icon and
 * a line, no box of its own), the list with a check on the current one, the recently used first, and a last entry that opens the full list.
 */
export function EnvironmentSwitcher({ onOpenAll }: { onOpenAll: () => void }) {
  const { environments, environment, recent, select } = useEnvironment();
  const [open, setOpen] = useState(false);
  const list = environments ?? [];
  const ordered = useMemo(() => {
    const used = recent.filter((name) => list.includes(name));
    return [...used, ...list.filter((name) => !used.includes(name))];
  }, [list, recent]);
  const current = environment === ALL_ENVIRONMENTS ? t("전체 환경") : environment ?? "";
  const choose = (name: string) => { setOpen(false); select(name); };
  const row = "gap-2 px-2 py-1.5";
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button type="button" role="combobox" aria-expanded={open} aria-label={t("환경")} className="flex h-9 w-full items-center justify-between gap-2 rounded-lg border border-border bg-background px-3 text-sm shadow-none outline-none transition-colors hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring">
          <span className="truncate">{current}</span>
          <ChevronsUpDown className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" sideOffset={6} className="w-[var(--radix-popover-trigger-width)] min-w-56 p-0">
        <Command loop>
          <CommandInput placeholder={t("환경 검색")} className="h-9 border-0 bg-transparent p-0 shadow-none ring-0 focus-visible:ring-0" />
          <CommandList className="max-h-72 p-1">
            <CommandEmpty>{t("결과가 없습니다")}</CommandEmpty>
            <CommandGroup className="p-0">
              {list.length > 1 && (
                <CommandItem value={t("전체 환경")} onSelect={() => choose(ALL_ENVIRONMENTS)} className={row}>
                  <span className="flex-1 truncate">{t("전체 환경")}</span>
                  <Check className={cn("size-4", environment === ALL_ENVIRONMENTS ? "opacity-100" : "opacity-0")} aria-hidden />
                </CommandItem>
              )}
              {ordered.map((name) => (
                <CommandItem key={name} value={name} onSelect={() => choose(name)} className={row}>
                  <span className="flex-1 truncate">{name}</span>
                  <Check className={cn("size-4", environment === name ? "opacity-100" : "opacity-0")} aria-hidden />
                </CommandItem>
              ))}
            </CommandGroup>
            <CommandSeparator className="my-1" />
            <CommandGroup className="p-0">
              <CommandItem value={t("전체 환경 보기")} onSelect={() => { setOpen(false); select(ALL_ENVIRONMENTS); onOpenAll(); }} className={row}>{t("전체 환경 보기")}</CommandItem>
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
