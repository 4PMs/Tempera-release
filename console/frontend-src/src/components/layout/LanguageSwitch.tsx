import { cn } from "@/lib/utils";
import { setLang, t, useLang, type Lang } from "@/i18n";

const OPTIONS: { id: Lang; short: string; label: string }[] = [
  { id: "ko", short: "KO", label: "한국어" },
  { id: "en", short: "EN", label: "English" },
];

/** Segmented KO | EN control for the login screen. */
export function LanguageSwitch({ className }: { className?: string }) {
  const lang = useLang();
  return (
    <div role="group" aria-label={t("언어")} className={cn("grid grid-cols-2 rounded-md border border-border bg-background p-0.5 text-xs", className)}>
      {OPTIONS.map((option) => (
        <button
          key={option.id}
          type="button"
          lang={option.id}
          aria-pressed={lang === option.id}
          onClick={() => setLang(option.id)}
          className={cn(
            "rounded border-0 px-2.5 py-1 font-medium shadow-none transition-colors",
            lang === option.id ? "bg-primary text-primary-foreground" : "bg-transparent text-muted-foreground hover:text-foreground",
          )}
        >
          {option.short}
        </button>
      ))}
    </div>
  );
}
