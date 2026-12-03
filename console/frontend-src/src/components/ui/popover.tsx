import { useCallback, useState, type ReactNode } from "react";
import { Popover as RadixPopover } from "radix-ui";
import { cn } from "@/lib/utils";

/**
 * Anchored panel that closes on outside click or Escape. `trigger` receives the open state; `children` can close it. The panel is drawn on the page, not
 * inside the place the trigger sits in, so a dialog or a scrolling area around the trigger never cuts it off; it opens below the trigger, or above it when
 * there is more room there, and scrolls when neither side has room for all of it.
 */
export function Popover({ trigger, children, align = "end", side = "bottom", className }: {
  trigger: (state: { open: boolean; toggle: () => void }) => ReactNode;
  children: ReactNode | ((close: () => void) => ReactNode);
  align?: "start" | "end";
  side?: "bottom" | "right";
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  return (
    <RadixPopover.Root open={open} onOpenChange={setOpen}>
      <RadixPopover.Anchor asChild>
        <div className="relative">{trigger({ open, toggle: () => setOpen((value) => !value) })}</div>
      </RadixPopover.Anchor>
      <RadixPopover.Portal>
        <RadixPopover.Content
          align={align === "end" ? "end" : "start"}
          side={side}
          sideOffset={8}
          collisionPadding={12}
          onOpenAutoFocus={(event) => event.preventDefault()}
          style={{ maxHeight: "var(--radix-popover-content-available-height)", minWidth: "max(14rem, var(--radix-popover-trigger-width))", overflowY: "auto" }}
          className={cn("z-[100] rounded-lg border border-border/80 bg-popover p-1.5 text-popover-foreground shadow-[0_16px_40px_oklch(0.2_0.02_250_/_0.16)] animate-in fade-in zoom-in-95 duration-150 motion-reduce:animate-none", className)}
        >
          {typeof children === "function" ? children(close) : children}
        </RadixPopover.Content>
      </RadixPopover.Portal>
    </RadixPopover.Root>
  );
}
