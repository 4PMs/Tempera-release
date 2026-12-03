import type { ReactNode } from "react";
import { LucideIcon } from "@/components/ui/icons";
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuLabel, ContextMenuSeparator, ContextMenuTrigger } from "./context-menu";

export type MenuEntry = { label: string; icon?: LucideIcon; onSelect: () => void; disabled?: boolean } | "separator";

/** Right click on a row opens a short menu of what can be done with it: its title (what was clicked) and the entries, groups split by a line. Entries that do not apply are left out by the caller. */
export function RowContextMenu({ title, entries, children }: { title?: string; entries: (MenuEntry | false | null | undefined | "")[]; children: ReactNode }) {
  const list = entries.filter((entry): entry is MenuEntry => Boolean(entry));
  if (list.length === 0) return <>{children}</>;
  return (
    <ContextMenu>
      <ContextMenuTrigger asChild>{children}</ContextMenuTrigger>
      <ContextMenuContent>
        {title && <><ContextMenuLabel>{title}</ContextMenuLabel><ContextMenuSeparator /></>}
        {list.map((entry, index) => entry === "separator" ? <ContextMenuSeparator key={index} /> : <ContextMenuItem key={index} disabled={entry.disabled} onSelect={entry.onSelect}>{entry.icon && <entry.icon aria-hidden />}{entry.label}</ContextMenuItem>)}
      </ContextMenuContent>
    </ContextMenu>
  );
}

export const copyText = (text: string) => { void navigator.clipboard?.writeText(text); };
