import { cn } from "@/lib/utils";

export type SegmentOption<T extends string> = { value: T; label: string; count?: number | string; dot?: string; icon?: React.ReactNode; /** Hover explanation for terms a first-time reader may not know. */ title?: string };

/** One filter/tab control for the whole console: a recessed track with a raised active segment. */
export function Segmented<T extends string>({ value, onChange, options, label, size = "md", role = "group", className }: {
  value: T;
  onChange: (value: T) => void;
  options: SegmentOption<T>[];
  label: string;
  size?: "sm" | "md";
  role?: "group" | "tablist";
  className?: string;
}) {
  const tabs = role === "tablist";
  return (
    <div role={role} aria-label={label} className={cn("inline-flex max-w-full gap-0.5 overflow-x-auto rounded-lg bg-secondary p-0.5", className)}>
      {options.map((option) => {
        const active = option.value === value;
        return (
          <button
            key={option.value}
            title={option.title}
            type="button"
            role={tabs ? "tab" : undefined}
            aria-selected={tabs ? active : undefined}
            aria-pressed={tabs ? undefined : active}
            onClick={() => onChange(option.value)}
            className={cn(
              "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border-0 font-medium shadow-none outline-none transition-colors focus-visible:ring-1 focus-visible:ring-ring",
              size === "sm" ? "h-6 px-2 text-xs" : "h-7 px-2.5 text-xs",
              active ? "bg-background text-foreground shadow-sm" : "bg-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {option.dot && <i className={cn("size-1.5 rounded-full", option.dot)} />}
            {option.icon}
            {option.label}
            {option.count != null && <span className={cn("rounded-full px-1.5 py-0.5 text-xs tabular-nums", active ? "bg-secondary text-secondary-foreground" : "bg-background/60 text-muted-foreground")}>{option.count}</span>}
          </button>
        );
      })}
    </div>
  );
}
