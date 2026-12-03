import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Checkbox as KitCheckbox, ControlGroup } from "@/components/ui/kit";

type Props = { label: string; hint?: ReactNode; required?: boolean; className?: string; as?: "label" | "div"; children: ReactNode };

/** Labelled form control: the ControlGroup with the label on top and the hint as its help text. */
export function Field({ label, hint, required, className, children }: Props) {
  return (
    <div className={cn("min-w-0 [&_[data-test=control-group]]:!max-w-none [&_[data-test=controls]]:!flex-1 [&_textarea]:!w-full", className)}>
      <ControlGroup label={required ? `${label} *` : label} help={hint} labelPosition="top">{children}</ControlGroup>
    </div>
  );
}

export function Checkbox({ checked, disabled, onChange, children }: { checked: boolean; disabled?: boolean; onChange: (checked: boolean) => void; children: ReactNode }) {
  return <KitCheckbox checked={checked} disabled={disabled} onChange={(_event: unknown, data: { checked: boolean }) => onChange(data.checked)}>{children}</KitCheckbox>;
}
