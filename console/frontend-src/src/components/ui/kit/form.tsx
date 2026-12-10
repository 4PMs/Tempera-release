// Form controls with the (event, { value }) change signature the pages already use, built on shadcn Input, Textarea, Checkbox, Popover and Command.
import * as React from "react";
import { Check, ChevronDown, Search as SearchIcon, X } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Input } from "../input";
import { Textarea } from "../input";
import { Checkbox as BaseCheckbox } from "../shadcn/checkbox";
import { Popover, PopoverContent, PopoverTrigger } from "../shadcn/popover";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandSeparator } from "../command";

type ValueChange = { value: string };

export function Text({ value, onChange, className, style, ...props }: Omit<React.ComponentProps<"input">, "onChange" | "value"> & { value?: string; onChange?: (event: React.ChangeEvent<HTMLInputElement>, data: ValueChange) => void }) {
  return <Input value={value ?? ""} onChange={(event) => onChange?.(event, { value: event.target.value })} className={className} style={style} {...props} />;
}

export function TextArea({ value, onChange, rowsMin, className, ...props }: Omit<React.ComponentProps<"textarea">, "onChange" | "value"> & { value?: string; rowsMin?: number; onChange?: (event: React.ChangeEvent<HTMLTextAreaElement>, data: ValueChange) => void }) {
  return <Textarea value={value ?? ""} rows={rowsMin} onChange={(event) => onChange?.(event, { value: event.target.value })} className={className} {...props} />;
}

export function Search({ value, onChange, inline: _inline, className, style, placeholder, ...props }: Omit<React.ComponentProps<"input">, "onChange" | "value" | "size"> & { value?: string; inline?: boolean; onChange?: (event: React.ChangeEvent<HTMLInputElement>, data: ValueChange) => void }) {
  return (
    <div className={cn("relative w-full", className)} style={style}>
      <SearchIcon className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <Input type="search" value={value ?? ""} placeholder={placeholder} onChange={(event) => onChange?.(event, { value: event.target.value })} className="pl-8" {...props} />
    </div>
  );
}

export function Checkbox({ checked, onChange, disabled, children, className }: { checked?: boolean; onChange?: (event: unknown, data: { checked: boolean }) => void; disabled?: boolean; children?: React.ReactNode; className?: string }) {
  return (
    <label className={cn("inline-flex items-center gap-2 text-sm", disabled && "opacity-50", className)}>
      <BaseCheckbox checked={Boolean(checked)} disabled={disabled} onCheckedChange={(next) => onChange?.({}, { checked: next === true })} />
      {children}
    </label>
  );
}

export function Switch({ selected, onClick, children, disabled, value, className, "aria-label": ariaLabel }: { selected?: boolean; onClick?: (event: React.MouseEvent, data: { value?: string; selected: boolean }) => void; appearance?: string; value?: string; disabled?: boolean; children?: React.ReactNode; className?: string; "aria-label"?: string }) {
  return (
    <button type="button" role="switch" aria-label={ariaLabel} aria-checked={Boolean(selected)} disabled={disabled} onClick={(event) => onClick?.(event, { value, selected: !selected })} className={cn("inline-flex items-center gap-2 border-0 bg-transparent p-0 text-sm shadow-none disabled:opacity-50", className)}>
      <span className={cn("relative h-4 w-7 rounded-full transition-colors", selected ? "bg-primary" : "bg-input")}><span className={cn("absolute left-0.5 top-0.5 size-3 rounded-full bg-background transition-transform", selected ? "translate-x-3" : "translate-x-0")} /></span>
      {children}
    </button>
  );
}

type Item = { kind: "option"; value: string; label: React.ReactNode; text: string; title?: string } | { kind: "heading"; label: React.ReactNode } | { kind: "divider" };

function collect(children: React.ReactNode): Item[] {
  const items: Item[] = [];
  React.Children.forEach(children, (child) => {
    if (!React.isValidElement(child)) return;
    const props = child.props as { value?: string | number | boolean; label?: React.ReactNode; children?: React.ReactNode; title?: string };
    if (child.type === Option) items.push({ kind: "option", value: String(props.value ?? ""), title: typeof props.title === "string" ? props.title : undefined, label: props.label ?? props.children, text: typeof (props.label ?? props.children) === "string" ? String(props.label ?? props.children) : String(props.value ?? "") });
    else if (child.type === Heading) items.push({ kind: "heading", label: props.children });
    else if (child.type === Divider) items.push({ kind: "divider" });
    else if (child.type === React.Fragment) items.push(...collect(props.children));
  });
  return items;
}

const Option = (_props: { value?: string | number | boolean; label?: React.ReactNode; children?: React.ReactNode; disabled?: boolean; /** Shown on hover in lists that support it (Multiselect). */ title?: string }) => null;
const Heading = (_props: { children?: React.ReactNode }) => null;
const Divider = () => null;

type SelectProps = {
  value?: string | number;
  onChange?: (event: unknown, data: { value?: string | number | boolean }) => void;
  filter?: boolean;
  inline?: boolean;
  disabled?: boolean;
  placeholder?: string;
  className?: string;
  style?: React.CSSProperties;
  id?: string;
  "aria-label"?: string;
  children?: React.ReactNode;
};

/** A button that opens a searchable list. Options are `Select.Option`, with `Select.Heading` and `Select.Divider` between them. */
export function Select({ value, onChange, filter, disabled, placeholder, className, style, id, "aria-label": ariaLabel, children }: SelectProps) {
  const [open, setOpen] = React.useState(false);
  const items = collect(children);
  const current = items.find((item) => item.kind === "option" && item.value === String(value ?? ""));
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button type="button" id={id} role="combobox" aria-expanded={open} aria-label={ariaLabel ?? (current?.kind === "option" && typeof current.label === "string" ? current.label : placeholder ?? "선택")} disabled={disabled} style={style} className={cn("inline-flex h-[30px] w-full min-w-0 items-center justify-between gap-2 rounded-lg border border-input bg-background px-2.5 text-sm shadow-none outline-none hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50", className)}>
          <span className={cn("truncate", !current && "text-muted-foreground")}>{current && current.kind === "option" ? current.label : placeholder ?? ""}</span>
          <ChevronDown className="size-4 shrink-0 opacity-60" aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-[--radix-popover-trigger-width] min-w-48 p-0">
        <Command>
          {filter && <CommandInput placeholder="검색" />}
          <CommandList>
            <CommandEmpty>결과 없음</CommandEmpty>
            {items.map((item, index) => item.kind === "divider" ? <CommandSeparator key={index} /> : item.kind === "heading" ? <div key={index} className="px-2 pb-1 pt-2 text-xs font-medium text-muted-foreground">{item.label}</div> : (
              <CommandItem key={index} value={`${item.text} ${item.value}`} onSelect={() => { onChange?.({}, { value: item.value }); setOpen(false); }}>
                <Check className={cn("size-4", item.value === String(value ?? "") ? "opacity-100" : "opacity-0")} aria-hidden />
                <span className="truncate">{item.label}</span>
              </CommandItem>
            ))}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
Select.Option = Option;
Select.Heading = Heading;
Select.Divider = Divider;

/** Several values picked from one list; the picked ones are named on the button. */
export function Multiselect({ values, value, onChange, placeholder, label, style, children }: { values?: string[]; value?: string[]; onChange?: (event: unknown, data: { values: string[] }) => void; inline?: boolean; compact?: boolean; style?: React.CSSProperties; placeholder?: string; label?: string; children?: React.ReactNode }) {
  const picked = values ?? value ?? [];
  const items = collect(children).filter((item): item is Extract<Item, { kind: "option" }> => item.kind === "option");
  const toggle = (next: string) => onChange?.({}, { values: picked.includes(next) ? picked.filter((item) => item !== next) : [...picked, next] });
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" aria-label={label ?? placeholder ?? "선택"} style={style} className="inline-flex h-[30px] w-full items-center justify-between gap-2 rounded-lg border border-input bg-background px-2.5 text-sm shadow-none outline-none hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring">
          <span className={cn("truncate", picked.length === 0 && "text-muted-foreground")}>{picked.length ? items.filter((item) => picked.includes(item.value)).map((item) => item.text).join(", ") : placeholder}</span>
          <ChevronDown className="size-4 shrink-0 opacity-60" aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-[--radix-popover-trigger-width] min-w-48 p-1">
        {items.map((item) => <label key={item.value} title={item.title} className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-accent"><BaseCheckbox checked={picked.includes(item.value)} onCheckedChange={() => toggle(item.value)} />{item.label}</label>)}
      </PopoverContent>
    </Popover>
  );
}
Multiselect.Option = Option;

export function ControlGroup({ label, help, labelPosition: _labelPosition, children }: { label?: React.ReactNode; help?: React.ReactNode; labelPosition?: string; children?: React.ReactNode }) {
  return (
    <div className="grid gap-1.5">
      {label && <div className="text-sm font-medium">{label}</div>}
      {children}
      {help && <p className="m-0 text-xs text-muted-foreground">{help}</p>}
    </div>
  );
}

export { X as RemoveIcon };
