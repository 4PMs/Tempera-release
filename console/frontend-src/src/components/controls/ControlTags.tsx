import { useEffect, useRef, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import type { Control } from "./coverage";

const POPOVER_WIDTH = 320;

/** Full list of linked controls, anchored under the trigger (fixed, so table overflow cannot clip it). */
function ControlPopover({ ids, byId, anchor, onClose }: { ids: string[]; byId: Map<string, Control>; anchor: DOMRect; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onPointer = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) onClose();
    };
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    window.addEventListener("scroll", onClose, true);
    window.addEventListener("resize", onClose);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", onClose, true);
      window.removeEventListener("resize", onClose);
    };
  }, [onClose]);
  const left = Math.max(8, Math.min(anchor.left, window.innerWidth - POPOVER_WIDTH - 8));
  const below = anchor.bottom + 6;
  const top = below + 260 > window.innerHeight ? Math.max(8, anchor.top - 6 - 260) : below;
  return (
    <div ref={ref} role="dialog" aria-label={t("연결된 검증 항목")} style={{ left, top, width: POPOVER_WIDTH }} className="fixed z-50 max-h-64 overflow-y-auto rounded-lg border border-border bg-popover p-2 text-left text-popover-foreground shadow-lg">
      <p className="m-0 px-2 pb-1.5 pt-1 text-xs font-medium text-muted-foreground">{t("연결된 검증 항목 {n}개", { n: ids.length })}</p>
      <ul className="m-0 flex list-none flex-col p-0">
        {ids.map((id) => {
          const control = byId.get(id);
          return (
            <li key={id} className="flex flex-col gap-0.5 rounded-md px-2 py-1.5 hover:bg-accent/50">
              <span className="flex items-center gap-2">
                <span className="font-mono text-xs font-medium">{id}</span>
                {control?.framework && <span className="text-xs text-muted-foreground">{control.framework}</span>}
              </span>
              {control && <span className="text-xs text-muted-foreground">{control.title}</span>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Compact list of control ids; "+N" opens the full list of linked controls. */
export function ControlTags({ ids, byId, max = 2, className }: { ids: string[]; byId: Map<string, Control>; max?: number; className?: string }) {
  const [anchor, setAnchor] = useState<DOMRect | null>(null);
  if (ids.length === 0) return <span className="text-muted-foreground">—</span>;
  const shown = ids.slice(0, max);
  const rest = ids.length - shown.length;
  return (
    <span className={cn("flex flex-wrap items-center gap-1", className)}>
      {shown.map((id) => (
        <span key={id} title={byId.get(id) ? `${id} · ${byId.get(id)!.title}` : id} className="whitespace-nowrap rounded bg-secondary px-1.5 py-0.5 font-mono text-xs text-muted-foreground">{id}</span>
      ))}
      {rest > 0 && (
        <button
          type="button"
          aria-haspopup="dialog"
          aria-expanded={anchor !== null}
          title={t("연결된 검증 항목 전체 보기")}
          onClick={(event) => setAnchor(anchor ? null : event.currentTarget.getBoundingClientRect())}
          className="h-auto whitespace-nowrap rounded border-0 bg-secondary px-1.5 py-0.5 text-xs font-normal text-muted-foreground shadow-none hover:bg-accent hover:text-foreground"
        >
          +{rest}
        </button>
      )}
      {anchor && <ControlPopover ids={ids} byId={byId} anchor={anchor} onClose={() => setAnchor(null)} />}
    </span>
  );
}
