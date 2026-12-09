import { useId, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export type RadioOption<T extends string> = { value: T; label: ReactNode; disabled?: boolean };

/**
 * One choice out of a few that exclude each other, all visible at once. Native radio inputs, so arrow keys, focus and form semantics
 * come from the browser; `label` names the group for assistive technology and is not drawn.
 */
export function RadioGroup<T extends string>({ value, onChange, options, label, disabled, className }: {
  value: T; onChange: (value: T) => void; options: RadioOption<T>[]; label: string; disabled?: boolean; className?: string;
}) {
  const name = useId();
  return (
    <div role="radiogroup" aria-label={label} className={cn("flex flex-wrap items-center gap-x-4 gap-y-1", className)}>
      {options.map((option) => {
        const off = disabled || option.disabled;
        return (
          <label key={option.value} className={cn("inline-flex min-h-7 items-center gap-1.5 text-sm", off ? "text-muted-foreground" : "cursor-pointer")}>
            <input type="radio" name={name} value={option.value} checked={value === option.value} disabled={off} onChange={() => onChange(option.value)} className="size-3.5 accent-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring" />
            {option.label}
          </label>
        );
      })}
    </div>
  );
}
