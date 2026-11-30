import { useEffect, useRef, useState, type ReactNode } from "react";
import { MoreHorizontal } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Button } from "./button";

export type RowMenuItem = { key: string; label: string; icon?: ReactNode; destructive?: boolean; hidden?: boolean; separatorBefore?: boolean; onSelect: () => void };

const MENU_WIDTH = 208;
const ITEM_HEIGHT = 36;

/** "⋯" actions menu for table rows. Fixed-positioned so table overflow cannot clip it. */
export function RowMenu({ label, items }: { label: string; items: RowMenuItem[] }) {
  const [anchor, setAnchor] = useState<DOMRect | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const visible = items.filter((item) => !item.hidden);
  useEffect(() => {
    if (!anchor) return;
    const close = () => setAnchor(null);
    const onPointer = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) close();
    };
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && close();
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
    };
  }, [anchor]);

  const height = visible.length * ITEM_HEIGHT + 12;
  const left = anchor ? Math.max(8, Math.min(anchor.right - MENU_WIDTH, window.innerWidth - MENU_WIDTH - 8)) : 0;
  const top = anchor ? (anchor.bottom + 4 + height > window.innerHeight ? Math.max(8, anchor.top - 4 - height) : anchor.bottom + 4) : 0;
  return (
    <>
      <Button
        variant="ghost"
        size="icon"
        className="size-8 text-muted-foreground"
        aria-label={label}
        title={label}
        aria-haspopup="menu"
        aria-expanded={anchor !== null}
        onClick={(event) => setAnchor(anchor ? null : event.currentTarget.getBoundingClientRect())}
      >
        <MoreHorizontal />
      </Button>
      {anchor && (
        <div ref={ref} role="menu" aria-label={label} style={{ left, top, width: MENU_WIDTH }} className="fixed z-50 rounded-lg border border-border bg-popover p-1.5 text-popover-foreground shadow-lg">
          {visible.map((item) => (
            <div key={item.key}>
              {item.separatorBefore && <div role="separator" className="-mx-1.5 my-1 h-px bg-border" />}
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setAnchor(null);
                  item.onSelect();
                }}
                className={cn(
                  "flex h-8 w-full items-center gap-2 rounded-md border-0 bg-transparent px-2 text-left text-sm font-normal shadow-none hover:bg-accent [&_svg]:size-4 [&_svg]:text-muted-foreground",
                  item.destructive && "text-destructive hover:bg-destructive/10 [&_svg]:text-destructive",
                )}
              >
                {item.icon}
                {item.label}
              </button>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
