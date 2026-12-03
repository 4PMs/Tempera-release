import { Check, Monitor, Moon, Sun } from "@/components/ui/icons";
import type { ReactNode } from "react";
import { msg, t } from "@/i18n";
import { cn } from "@/lib/utils";
import { LanguageSwitch } from "./LanguageSwitch";
import type { Density, ThemeMode } from "../../app/useTheme";
import { Switch } from "../ui/kit";

const MODE_OPTIONS: { id: ThemeMode; label: string; icon: typeof Sun }[] = [
  { id: "light", label: msg("라이트"), icon: Sun },
  { id: "dark", label: msg("다크"), icon: Moon },
  { id: "system", label: msg("시스템"), icon: Monitor },
];

const DENSITY_OPTIONS: { id: Density; label: string }[] = [
  { id: "comfortable", label: msg("여유 있게") },
  { id: "compact", label: msg("촘촘하게") },
];

const localZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const TIMEZONE_OPTIONS = (): { id: string; label: string }[] => {
  const local = localZone();
  const fixed = [{ id: "UTC", label: "UTC" }, { id: "Asia/Seoul", label: "Asia/Seoul (KST)" }];
  return fixed.some((option) => option.id === local) ? fixed : [...fixed, { id: local, label: `${local} (${t("이 브라우저")})` }];
};

/** Console display and assistant preferences. */
export type PreferencesProps = {
  mode: ThemeMode;
  density: Density;
  timezone: string;
  assistantEnabled: boolean;
  onAssistantEnabledChange: (value: boolean) => void;
  onModeChange: (value: ThemeMode) => void;
  onDensityChange: (value: Density) => void;
  onTimezoneChange: (value: string) => void;
};

/** The preference controls on their own, for the sidebar's account menu. */
export function PreferencesPanel({ mode, density, timezone, assistantEnabled, onAssistantEnabledChange, onModeChange, onDensityChange, onTimezoneChange }: PreferencesProps) {
  return (
      <div role="group" aria-label={t("환경 설정")} className="space-y-4 p-3 text-sm">
        <PreferenceSection label={t("화면 모드")}>
          <div className="grid grid-cols-3 gap-1 rounded-lg bg-secondary p-0.5">
            {MODE_OPTIONS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                aria-pressed={mode === id}
                onClick={() => onModeChange(id)}
                className={cn(
                  "flex h-8 items-center justify-center gap-1.5 rounded-md border-0 px-2 text-xs font-medium shadow-none transition-colors",
                  mode === id ? "bg-background text-foreground shadow-sm" : "bg-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                <Icon className="size-3.5" />
                {t(label)}
              </button>
            ))}
          </div>
        </PreferenceSection>

        <PreferenceSection label={t("정보 밀도")}>
          <div className="grid grid-cols-2 gap-1 rounded-lg bg-secondary p-0.5">
            {DENSITY_OPTIONS.map(({ id, label }) => (
              <button
                key={id}
                type="button"
                aria-pressed={density === id}
                onClick={() => onDensityChange(id)}
                className={cn(
                  "flex h-8 items-center justify-center rounded-md border-0 px-2 text-xs font-medium shadow-none transition-colors",
                  density === id ? "bg-background text-foreground shadow-sm" : "bg-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                {t(label)}
              </button>
            ))}
          </div>
        </PreferenceSection>

        <PreferenceSection label={t("시간대")}>
          <div role="radiogroup" aria-label={t("시간대")} className="grid gap-0.5">
            {TIMEZONE_OPTIONS().map(({ id, label }) => (
              <button
                key={id}
                type="button"
                role="radio"
                aria-checked={timezone === id}
                onClick={() => onTimezoneChange(id)}
                className="flex h-8 items-center gap-2 rounded-md border-0 bg-transparent px-2 text-left text-xs font-normal text-foreground shadow-none hover:bg-accent"
              >
                <span className="flex-1">{label}</span>
                {timezone === id && <Check className="size-3.5 text-primary" strokeWidth={2.5} />}
              </button>
            ))}
          </div>
        </PreferenceSection>

        <PreferenceSection label={t("언어")}>
          <LanguageSwitch className="w-28" />
        </PreferenceSection>
        <PreferenceSection label={t("Tempera 챗봇")}>
          <Switch selected={assistantEnabled} onClick={(_event, { selected }) => onAssistantEnabledChange(selected)}>{t("챗봇 사용")}</Switch>
        </PreferenceSection>
      </div>
  );
}

function PreferenceSection({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <h3 className="m-0 text-xs font-semibold text-muted-foreground">{label}</h3>
      {children}
    </section>
  );
}
