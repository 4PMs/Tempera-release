// Dropdown + Menu on shadcn's dropdown-menu. `Dropdown toggle={...}` opens a `Menu` of Items, Headings and Dividers.
import * as React from "react";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "../dropdown-menu";
import { Button } from "./button";
import { cn } from "@/lib/utils";

type DropdownProps = { open?: boolean; onRequestOpen?: () => void; onRequestClose?: () => void; closeReasons?: string[]; toggle?: React.ReactElement; label?: React.ReactNode; appearance?: string; disabled?: boolean; "aria-label"?: string; align?: "start" | "end"; children?: React.ReactNode };

function Dropdown({ open, onRequestOpen, onRequestClose, toggle, label, appearance = "secondary", disabled, "aria-label": ariaLabel, align = "start", children }: DropdownProps) {
  return (
    <DropdownMenu open={open} onOpenChange={open === undefined ? undefined : (next) => (next ? onRequestOpen?.() : onRequestClose?.())}>
      <DropdownMenuTrigger asChild disabled={disabled}>
        {toggle ?? <Button appearance={appearance} label={label} isMenu disabled={disabled} aria-label={ariaLabel} />}
      </DropdownMenuTrigger>
      <DropdownMenuContent align={align}>{children}</DropdownMenuContent>
    </DropdownMenu>
  );
}

function Menu({ children, style, className }: { children?: React.ReactNode; style?: React.CSSProperties; className?: string }) {
  return <div style={style} className={className}>{children}</div>;
}
Menu.Item = function MenuItem({ onClick, disabled, active, children, className, ...rest }: { onClick?: (event: React.SyntheticEvent) => void; disabled?: boolean; active?: boolean; children?: React.ReactNode; className?: string; "aria-current"?: React.AriaAttributes["aria-current"] }) {
  return (
    <DropdownMenuItem disabled={disabled} onSelect={(event) => onClick?.(event as unknown as React.SyntheticEvent)} className={cn(active && "bg-accent font-medium", className)} {...rest}>{children}</DropdownMenuItem>
  );
};
Menu.Heading = function MenuHeading({ children }: { children?: React.ReactNode }) {
  return <DropdownMenuLabel className="px-2 py-1.5 text-xs font-medium text-muted-foreground">{children}</DropdownMenuLabel>;
};
Menu.Divider = function MenuDivider() {
  return <div role="separator" className="-mx-1 my-1 h-px bg-border" />;
};

export { Dropdown, Menu };
