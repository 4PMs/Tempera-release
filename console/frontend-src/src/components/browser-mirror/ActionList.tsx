import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Search } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { opLabel, subtitleOf } from "./labels";
import { clock, type TraceAction } from "./traceModel";
import type { TimeWindow } from "./Timeline";

/** The actions in order, as the trace viewer's action list: the name, what it acted on beneath it, how long it took beside it. A time selected on the timeline narrows the list. */
export function ActionList({ actions, selected, window: stretch, onSelect, onShowAll }: { actions: TraceAction[]; selected: number; window: TimeWindow | null; onSelect: (index: number) => void; onShowAll: () => void }) {
  const [filter, setFilter] = useState("");
  const list = useRef<HTMLDivElement>(null);
  // The browser does not report how long an action took, only when the next began: when every gap is the same it says nothing, so it is left out.
  const uniform = actions.length > 2 && new Set(actions.slice(0, -1).map((action) => Math.round(action.end - action.start))).size <= 1;
  const shown = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    return actions.filter((action) =>
      (!stretch || (action.start <= stretch.end && action.end >= stretch.start))
      && (!needle || `${opLabel(action.op)} ${subtitleOf(action)}`.toLowerCase().includes(needle)));
  }, [actions, stretch, filter]);

  useEffect(() => { list.current?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" }); }, [selected]);

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    const at = shown.findIndex((action) => action.index === selected);
    const next = shown[Math.max(0, Math.min(shown.length - 1, at + (event.key === "ArrowDown" ? 1 : -1)))];
    if (next) onSelect(next.index);
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <label className="relative m-2 mb-0 block">
        <Search className="pointer-events-none absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <input value={filter} onChange={(event) => setFilter(event.target.value)} aria-label={t("액션 필터")} placeholder={t("액션 필터")} className="h-8 w-full rounded-md border border-border bg-background pl-7 pr-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring" />
      </label>
      {stretch && <Button type="button" variant="ghost" size="sm" className="mx-2 mt-1 h-7 justify-start text-xs" onClick={onShowAll}>{t("모두 보기")}</Button>}
      <div ref={list} role="listbox" aria-label={t("액션")} tabIndex={0} onKeyDown={onKeyDown} className="min-h-0 flex-1 overflow-y-auto p-1.5 outline-none">
        {shown.length === 0 && <p className="m-0 px-2 py-6 text-center text-sm text-muted-foreground">{actions.length ? t("조건에 맞는 액션이 없습니다") : t("아직 액션이 없습니다")}</p>}
        {shown.map((action) => {
          const subtitle = subtitleOf(action);
          return (
            <button
              key={action.index}
              type="button"
              role="option"
              aria-selected={action.index === selected}
              aria-current={action.index === selected}
              onClick={() => onSelect(action.index)}
              className={cn("flex w-full flex-col gap-0.5 rounded-md border-0 bg-transparent px-2 py-1.5 text-left shadow-none transition-colors hover:bg-accent/60", action.index === selected && "bg-accent")}
            >
              <span className="flex items-center gap-2">
                <span className={cn("min-w-0 flex-1 truncate text-sm font-medium", !action.ok && "text-destructive")}>{opLabel(action.op)}</span>
                {action.canary && <i className="size-1.5 shrink-0 rounded-full bg-warning-solid" title="Canary" />}
                {!uniform && <span className="shrink-0 font-mono text-xs tabular-nums text-muted-foreground" title={t("다음 액션까지")}>{clock(Math.max(0, action.end - action.start))}</span>}
              </span>
              {subtitle && <span className="truncate font-mono text-xs text-muted-foreground" title={subtitle}>{subtitle}</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}
