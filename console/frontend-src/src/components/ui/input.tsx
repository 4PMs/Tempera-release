import * as React from "react";
import { Check, ChevronDown } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Popover } from "./popover";
import { selectOptions } from "./selectOptions";

const field =
  "h-[30px] w-full rounded-lg border border-border bg-card px-3 text-sm text-foreground shadow-none outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50";

function Input({ className, ...props }: React.ComponentProps<"input">) {
  return <input className={cn(field, className)} {...props} />;
}

type SelectProps = Omit<React.ComponentProps<"select">, "onChange" | "value" | "defaultValue"> & {
  value?: string | number;
  defaultValue?: string | number;
  onChange?: React.ChangeEventHandler<HTMLSelectElement>;
};

function Select({ className, children, value, defaultValue, onChange, disabled, id, name, title, "aria-label": ariaLabel, "aria-labelledby": ariaLabelledBy, "aria-describedby": ariaDescribedBy, "aria-invalid": ariaInvalid, "aria-required": ariaRequired }: SelectProps) {
  const options = selectOptions(children);
  const [uncontrolledValue, setUncontrolledValue] = React.useState(String(defaultValue ?? ""));
  const selectedValue = String(value ?? uncontrolledValue);
  const selected = options.find((option) => option.kind === "option" && option.value === selectedValue);
  const selectedLabel = selected?.label ?? "";

  const emitChange = (next: string) => {
    if (value === undefined) setUncontrolledValue(next);
    const target = { value: next, name: name ?? "" } as unknown as HTMLSelectElement;
    onChange?.({ target, currentTarget: target } as React.ChangeEvent<HTMLSelectElement>);
  };

  return (
    <Popover
      align="start"
      className="max-h-96 max-w-[min(28rem,calc(100vw-1.5rem))] overflow-y-auto p-1"
      trigger={({ toggle, open }) => (
        <button
          type="button"
          id={id}
          name={name}
          title={title}
          disabled={disabled}
          aria-label={ariaLabel}
          aria-labelledby={ariaLabelledBy}
          aria-describedby={ariaDescribedBy}
          aria-invalid={ariaInvalid}
          aria-required={ariaRequired}
          aria-haspopup="listbox"
          aria-expanded={open}
          onClick={(event) => {
            event.stopPropagation();
            toggle();
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown" || event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              toggle();
            }
          }}
          className={cn(
            field,
            "flex w-full items-center justify-between gap-3 text-left transition-colors hover:border-primary/45 hover:bg-accent/35 focus-visible:border-primary/60",
            open && "border-primary/60 ring-2 ring-ring/20",
            className,
          )}
        >
          <span className="min-w-0 flex-1 truncate">{selectedLabel}</span>
          <ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform", open && "rotate-180 text-primary")} aria-hidden="true" />
        </button>
      )}
    >
      {(close) => (
        <div role="listbox" aria-label={ariaLabel}>
          {options.map((option, index) => {
            if (option.kind === "group") return <div key={`group-${index}`} role="presentation" className="px-3 pb-1 pt-2 text-xs font-medium text-muted-foreground">{option.label}</div>;
            const optionValue = option.value;
            const active = optionValue === selectedValue;
            const optionDisabled = option.disabled;
            return (
              <button
                key={`${optionValue}-${index}`}
                type="button"
                role="option"
                aria-selected={active}
                disabled={optionDisabled}
                onClick={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                  if (optionDisabled) return;
                  emitChange(optionValue);
                  close();
                }}
                className={cn(
                  "flex min-h-9 w-full items-center gap-2 rounded-md border-0 px-3 py-1.5 text-left text-sm shadow-none transition-colors",
                  active ? "bg-primary font-medium text-primary-foreground" : "text-foreground hover:bg-accent hover:text-accent-foreground",
                  optionDisabled && "cursor-not-allowed opacity-40",
                )}
              >
                <span className={cn("grid size-4 shrink-0 place-items-center rounded-full", active ? "bg-primary-foreground/20" : "text-transparent")}>
                  <Check className="size-3" strokeWidth={2.75} />
                </span>
                <span className="min-w-0 flex-1 truncate">{option.label}</span>
              </button>
            );
          })}
        </div>
      )}
    </Popover>
  );
}

export { Input, Select };

function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return <textarea className={cn(field, "h-auto min-h-24 resize-y py-2 leading-relaxed", className)} {...props} />;
}

export { Textarea };
