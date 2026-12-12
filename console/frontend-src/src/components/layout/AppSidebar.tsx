import { useEffect, useState } from "react";
import { ChevronRight } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarHeader, SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarMenuSub, SidebarMenuSubButton, SidebarMenuSubItem, SidebarRail, useSidebar } from "@/components/ui/sidebar/sidebar";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/sidebar/collapsible";
import { SIDEBAR_ENTRIES, type NavItem, type NavPage, type SidebarEntry } from "./nav";
import { EnvironmentSwitcher } from "./EnvironmentSwitcher";
import { AccountMenu, type AccountUser } from "./AccountMenu";
import type { PreferencesProps } from "./PreferencesPopover";

type Props = {
  page: NavPage;
  view?: string;
  onHome: () => void;
  onSelect: (item: NavItem) => void;
  onOpenEnvironments: () => void;
  user?: AccountUser | null;
  onLogout?: () => void;
  preferences?: PreferencesProps;
};

const isActive = (item: NavItem, page: NavPage, view?: string) => item.page === page && (item.view == null || item.view === view);

type GroupEntry = Extract<SidebarEntry, { kind: "group" }>;

/** A toggle group (shadcn-admin's collapsible nav item). It opens by itself when the current page is inside it. On the narrow rail it is one icon, and pressing it opens the sidebar with the group open: no tooltip and no flyout. */
function NavGroup({ entry, page, view, onSelect }: { entry: GroupEntry; page: NavPage; view?: string; onSelect: (item: NavItem) => void }) {
  const holdsCurrent = entry.items.some((item) => isActive(item, page, view));
  const [opened, setOpened] = useState(holdsCurrent);
  useEffect(() => { if (holdsCurrent) setOpened(true); }, [holdsCurrent]);
  const label = t(entry.label);
  const { state, isMobile, setOpen } = useSidebar();

  if (state === "collapsed" && !isMobile) {
    return (
      <SidebarMenuItem>
        <SidebarMenuButton isActive={holdsCurrent} aria-label={label} onClick={() => { setOpened(true); setOpen(true); }}><entry.icon /><span className="group-data-[collapsible=icon]:hidden">{label}</span></SidebarMenuButton>
      </SidebarMenuItem>
    );
  }

  return (
    <Collapsible asChild open={opened} onOpenChange={setOpened} className="group/collapsible">
      <SidebarMenuItem>
        <CollapsibleTrigger asChild>
          <SidebarMenuButton isActive={false} className={holdsCurrent ? "font-medium" : undefined}>
            <entry.icon />
            <span>{label}</span>
            <ChevronRight className="ml-auto transition-transform duration-200 group-data-[state=open]/collapsible:rotate-90" aria-hidden />
          </SidebarMenuButton>
        </CollapsibleTrigger>
        <CollapsibleContent>
          <SidebarMenuSub>
            {entry.items.map((item) => (
              <SidebarMenuSubItem key={item.id}>
                <SidebarMenuSubButton asChild isActive={isActive(item, page, view)}>
                  <button type="button" onClick={() => onSelect(item)} aria-current={isActive(item, page, view) ? "page" : undefined}><span>{t(item.label)}</span></button>
                </SidebarMenuSubButton>
              </SidebarMenuSubItem>
            ))}
          </SidebarMenuSub>
        </CollapsibleContent>
      </SidebarMenuItem>
    </Collapsible>
  );
}

/** The left frame (shadcn-admin's AppSidebar): logo and environment on top, standalone pages and toggle groups below. No captions. */
export function AppSidebar({ page, view, onHome, onSelect, onOpenEnvironments, user, onLogout, preferences }: Props) {
  return (
    <Sidebar collapsible="icon" variant="sidebar" role="complementary" aria-label={t("사이드바")}>
      {/* The logo sits in a band as tall as the bar across the top of the page (h-12), centred in it up and down, on the left line the menu icons below it start on (16px), 24px tall: left-aligned like everything under it, and quiet enough not to compete with the data. */}
      <SidebarHeader className="gap-0 p-0">
        <div className="flex h-12 shrink-0 items-center justify-start border-b border-border px-4 group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:px-0">
          <button type="button" onClick={onHome} aria-label={t("개요로 이동")} className="flex h-8 items-center border-0 bg-transparent p-0 shadow-none">
            {/* The wordmark is hidden with `!` on the collapsed rail: `dark:block` and the collapse variant have the same
                specificity, so without it the dark logo stayed on screen next to the icon and spilled out of the rail. */}
            <img src="/logo-header.png" alt="Tempera" className="h-6 w-auto group-data-[collapsible=icon]:hidden! dark:hidden" />
            <img src="/logo-header-dark.png" alt="Tempera" className="hidden h-6 w-auto dark:block group-data-[collapsible=icon]:hidden!" />
            <img src="/favicon.png" alt="Tempera" className="hidden size-7 object-contain group-data-[collapsible=icon]:block" />
          </button>
        </div>
        <div className="px-3 py-3 group-data-[collapsible=icon]:hidden"><EnvironmentSwitcher onOpenAll={onOpenEnvironments} /></div>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup className="py-1">
          <SidebarGroupContent>
            <SidebarMenu>
              {SIDEBAR_ENTRIES.map((entry) => entry.kind === "group" ? (
                <NavGroup key={entry.id} entry={entry} page={page} view={view} onSelect={onSelect} />
              ) : (
                <SidebarMenuItem key={entry.item.id}>
                  <SidebarMenuButton isActive={isActive(entry.item, page, view)} aria-label={t(entry.item.label)} onClick={() => onSelect(entry.item)} aria-current={isActive(entry.item, page, view) ? "page" : undefined}>
                    <entry.item.icon />
                    <span className="group-data-[collapsible=icon]:hidden">{t(entry.item.label)}</span>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter className="border-t border-border p-2">
        <AccountMenu user={user} onLogout={onLogout} preferences={preferences} />
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}
