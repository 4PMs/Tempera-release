import { Dialog } from "radix-ui";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { NAV_ITEMS, type NavItem } from "./nav";
import { t } from "@/i18n";

export type PaletteEntry = { id: string; label: string; hint: string; group: string; icon?: NavItem["icon"]; run: () => void };

type Props = { open: boolean; onClose: () => void; entries: PaletteEntry[] };

export function navEntries(onSelect: (item: NavItem) => void): PaletteEntry[] {
  return NAV_ITEMS.map((item) => ({ id: item.id, label: t(item.label), hint: t(item.hint), group: t("이동"), icon: item.icon, run: () => onSelect(item) }));
}

/** Ctrl K: shadcn's command dialog (Radix Dialog + cmdk). One line per page, the hint on the right, grouped, filtered by cmdk. */
export function CommandPalette({ open, onClose, entries }: Props) {
  const groups = entries.reduce<Map<string, PaletteEntry[]>>((map, entry) => map.set(entry.group, [...(map.get(entry.group) ?? []), entry]), new Map());
  return (
    <Dialog.Root open={open} onOpenChange={(next) => { if (!next) onClose(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-[4000] bg-black/40 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0" />
        <Dialog.Content
          aria-label={t("명령 팔레트")}
          aria-describedby={undefined}
          className="fixed left-1/2 top-[16vh] z-[4001] w-[calc(100%-2rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-lg border border-border bg-popover text-popover-foreground shadow-lg outline-none data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95"
        >
          <Dialog.Title className="sr-only">{t("명령 팔레트")}</Dialog.Title>
          <Command loop className="[&_[data-slot=command-input-wrapper]]:h-12 [&_[data-slot=command-input-wrapper]]:px-4">
            <CommandInput placeholder={t("페이지, 시나리오, Run 검색…")} className="h-12 rounded-none border-0 bg-transparent p-0 shadow-none ring-0 focus:border-0 focus:shadow-none focus:outline-none focus:ring-0 focus-visible:outline-none" />
            <CommandList className="max-h-[22rem] p-1">
              <CommandEmpty>{t("결과가 없습니다")}</CommandEmpty>
              {[...groups].map(([group, items]) => (
                <CommandGroup key={group} heading={group}>
                  {items.map((entry) => {
                    const Icon = entry.icon;
                    return (
                      <CommandItem key={entry.id} value={`${entry.label} ${entry.hint}`} onSelect={() => { onClose(); entry.run(); }} className="gap-3 px-2.5 py-2">
                        {Icon ? <Icon /> : <span className="size-4" />}
                        <span className="shrink-0">{entry.label}</span>
                        <span className="ml-auto min-w-0 truncate pl-4 text-xs text-muted-foreground max-sm:hidden">{entry.hint}</span>
                      </CommandItem>
                    );
                  })}
                </CommandGroup>
              ))}
            </CommandList>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
