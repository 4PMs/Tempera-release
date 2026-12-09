import { useId } from "react";
import { Ban, Check, UserCheck } from "lucide-react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";

export type Decision = "allow" | "require_approval" | "deny";

// One tone per outcome, so a column of them reads at a glance: green lets it through, amber stops for a person, red blocks. The icon says the same for anyone who cannot tell the colors apart.
const OPTIONS = [
  { value: "allow", label: "허용", Icon: Check, on: "peer-checked:border-success-solid/50 peer-checked:bg-success-solid/15 peer-checked:text-success" },
  { value: "require_approval", label: "승인 필요", Icon: UserCheck, on: "peer-checked:border-warning-solid/60 peer-checked:bg-warning-solid/15 peer-checked:text-warning" },
  { value: "deny", label: "차단", Icon: Ban, on: "peer-checked:border-destructive-solid/50 peer-checked:bg-destructive-solid/10 peer-checked:text-destructive" },
] as const;

/** Three outcomes in one segmented control. Native radios underneath, so arrow keys and form semantics come from the browser. `value` "" selects none. */
export function DecisionControl({ value, onChange, label, disabled, className }: { value: Decision | ""; onChange: (value: Decision) => void; label: string; disabled?: boolean; className?: string }) {
  const name = useId();
  return (
    <div role="radiogroup" aria-label={label} className={cn("inline-flex", className)}>
      {OPTIONS.map(({ value: option, label: text, Icon, on }) => (
        <label key={option} className={cn("relative -ml-px first:ml-0", disabled ? "cursor-default" : "cursor-pointer")}>
          <input type="radio" name={name} value={option} checked={value === option} disabled={disabled} onChange={() => onChange(option)} className="peer sr-only" />
          <span className={cn("inline-flex h-8 items-center gap-1.5 border border-border bg-card px-3 text-sm text-muted-foreground transition-colors peer-checked:font-medium peer-focus-visible:z-10 peer-focus-visible:ring-2 peer-focus-visible:ring-ring",
            "peer-checked:relative", !disabled && "hover:bg-accent/40", option === "allow" && "rounded-l-lg", option === "deny" && "rounded-r-lg", on)}>
            <Icon className="size-3.5" aria-hidden />{t(text)}
          </span>
        </label>
      ))}
    </div>
  );
}
