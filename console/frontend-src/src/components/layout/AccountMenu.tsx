import { useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { ChevronsUpDown } from "@/components/ui/icons";
import { Button, Dropdown, Menu, Modal } from "@/components/ui/kit";
import { PreferencesPanel, type PreferencesProps } from "./PreferencesPopover";

export type AccountUser = { name: string; email: string; provider?: string };

const PROVIDER_LABELS: Record<string, string> = { google: "Google", github: "GitHub", oidc: "SSO" };

const initials = (name: string) => {
  const words = name.match(/[\p{L}\p{N}]+/gu) ?? [];
  const first = words[0] ?? "U";
  const last = words[words.length - 1] ?? first;
  return (words.length > 1 && /^[A-Za-z]/.test(first) ? first.charAt(0) + last.charAt(0) : first.charAt(0)).toUpperCase();
};

function Avatar({ name, className }: { name: string; className?: string }) {
  return (
    <span className={cn("flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/12 text-xs font-semibold text-primary", className)} aria-hidden="true">
      {initials(name)}
    </span>
  );
}

type Props = { user?: AccountUser | null; onLogout?: () => void; preferences?: PreferencesProps };

/** The sidebar account menu: who is signed in, preferences, and sign out. */
export function AccountMenu({ user, onLogout, preferences }: Props) {
  const [prefsOpen, setPrefsOpen] = useState(false);
  const returnFocus = useRef<null>(null);
  const name = user?.name?.trim() || user?.email?.trim() || "User";
  const email = user?.email?.trim() || "";
  const provider = user?.provider ? PROVIDER_LABELS[user.provider] ?? user.provider : undefined;

  return (
    <>
      <Dropdown toggle={
        <Button appearance="subtle" aria-label={t("프로필")} className="h-auto min-h-12 w-full min-w-0 justify-start gap-2 px-2 py-2 group-data-[collapsible=icon]:size-8 group-data-[collapsible=icon]:min-h-8 group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:p-0" label={
          <>
            <Avatar name={name} />
            <span className="min-w-0 flex-1 text-left group-data-[collapsible=icon]:hidden">
              <span className="block truncate text-xs font-medium">{name}</span>
              {(email || provider) && <span className="block truncate text-xs font-normal text-muted-foreground">{email || provider}</span>}
            </span>
            <ChevronsUpDown className="shrink-0 text-muted-foreground group-data-[collapsible=icon]:hidden" aria-hidden />
          </>
        } />
      }>
        <Menu style={{ minWidth: 220 }}>
          <Menu.Heading>{name}{(email || provider) && <span style={{ display: "block", fontWeight: 400 }}>{email || provider}</span>}</Menu.Heading>
          {preferences && <Menu.Item onClick={() => setPrefsOpen(true)}>{t("환경설정")}</Menu.Item>}
          {onLogout && <Menu.Divider />}
          {onLogout && <Menu.Item onClick={onLogout}>{t("로그아웃")}</Menu.Item>}
        </Menu>
      </Dropdown>
      {preferences && (
        <Modal open={prefsOpen} returnFocus={returnFocus} onRequestClose={() => setPrefsOpen(false)} style={{ width: 360 }}>
          <Modal.Header title={t("환경설정")} onRequestClose={() => setPrefsOpen(false)} />
          <Modal.Body><PreferencesPanel {...preferences} /></Modal.Body>
        </Modal>
      )}
    </>
  );
}
