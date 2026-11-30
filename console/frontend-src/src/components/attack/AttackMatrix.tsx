import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronLeft, ChevronRight } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { getLang, t } from "@/i18n";
import { attackUrl, SUBTECHNIQUES, subCount, tacticLabel, TACTICS, TECHNIQUES, type Technique } from "./attackData";
import { cellColor, textOn, type Layer } from "./layers";
import { Tooltip as HoverCard } from "@/components/ui/tremor/Tooltip";
import { VERDICT_SHAPE } from "../run-analysis/AttackTimeline";
import type { BenchRun } from "./runsData";

type Col = { tactic: (typeof TACTICS)[number]; rows: Technique[] };
/** One column per tactic, techniques stacked by id — the ATT&CK Navigator layout. */
const MATRIX: Col[] = TACTICS.map((tactic) => ({
  tactic,
  rows: TECHNIQUES.filter((technique) => technique.tactics.includes(tactic.id)).sort((a, b) => a.id.localeCompare(b.id)),
}));
const EXPANDABLE = TECHNIQUES.filter((technique) => subCount(technique.id) > 0).map((technique) => technique.id);

/** Readable fixed column width; the matrix slides sideways instead of squeezing technique names. */
const COL_W = 176;

const isMatch = (technique: Technique, q: string) => !q || `${technique.id} ${technique.name}`.toLowerCase().includes(q);

/**
 * The ATT&CK matrix, colored by the active layer (Navigator-style). Color encodes the layer
 * score; the cell itself shows the technique name and id, not the number. "hideUnscored"
 * drops techniques (and empty tactic columns) the layer does not touch, so the default view
 * fits on screen. Techniques with sub-techniques expand inline.
 */
export function AttackMatrix({ layer, query, selectedId, expandAll, hideUnscored, onSelect, legend, runsById }: {
  layer: Layer;
  query: string;
  selectedId?: string;
  expandAll: boolean;
  hideUnscored: boolean;
  onSelect: (techniqueId: string) => void;
  legend?: ReactNode;
  /** The Runs by id, for the list in the popup of a technique. */
  runsById?: Map<string, BenchRun>;
}) {
  const q = query.trim().toLowerCase();
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  useEffect(() => { setExpanded(expandAll ? new Set(EXPANDABLE) : new Set()); }, [expandAll]);
  const toggle = (id: string) => setExpanded((current) => {
    const next = new Set(current);
    next.has(id) ? next.delete(id) : next.add(id);
    return next;
  });

  const columns = useMemo(() => {
    if (!hideUnscored) return MATRIX;
    return MATRIX
      .map((col) => ({ tactic: col.tactic, rows: col.rows.filter((technique) => layer.cells.has(technique.id)) }))
      .filter((col) => col.rows.length > 0);
  }, [layer, hideUnscored]);

  // Slider state: which tactic columns are on screen and whether either side has more.
  const scroller = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ first: 0, last: 0, left: false, right: false });
  const measure = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    const step = COL_W + 1;
    setView({
      first: Math.floor(el.scrollLeft / step),
      last: Math.min(columns.length - 1, Math.ceil((el.scrollLeft + el.clientWidth) / step) - 1),
      left: el.scrollLeft > 2,
      right: el.scrollLeft + el.clientWidth < el.scrollWidth - 2,
    });
  }, [columns.length]);
  useEffect(() => {
    measure();
    const el = scroller.current;
    if (!el) return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [measure]);
  const slide = (direction: 1 | -1) => {
    const el = scroller.current;
    if (el) el.scrollBy({ left: direction * Math.max(COL_W, el.clientWidth - COL_W), behavior: "smooth" });
  };
  const jumpTo = (index: number) => scroller.current?.scrollTo({ left: index * (COL_W + 1), behavior: "smooth" });

  const matched = q ? columns.reduce((sum, col) => sum + col.rows.filter((technique) => isMatch(technique, q)).length, 0) : 0;
  if (columns.length === 0) {
    return <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("이 레이어에 점수가 매겨진 기법이 없습니다.")}</div>;
  }

  return (
    <div className="overflow-hidden rounded-lg border border-border bg-card">
      {/* Tactic navigator: every tactic stays reachable in one click; the ones on screen are highlighted. */}
      {(view.left || view.right) && <div className="flex items-center gap-1.5 border-b border-border px-1.5 py-1.5">
        <SlideButton direction={-1} disabled={!view.left} onClick={() => slide(-1)} />
        <div className="flex min-w-0 flex-1 gap-1 overflow-x-auto" role="tablist" aria-label={t("전술 이동")}>
          {columns.map(({ tactic, rows }, index) => {
            const visible = index >= view.first && index <= view.last;
            const scoredCount = rows.filter((technique) => layer.cells.has(technique.id)).length;
            return (
              <button
                key={tactic.id}
                type="button"
                role="tab"
                aria-selected={visible}
                onClick={() => jumpTo(index)}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-none border-0 border-b-2 bg-transparent px-2.5 py-1 text-xs font-medium shadow-none transition-colors",
                  visible ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                {tacticLabel(tactic, getLang() === "en")}
                {scoredCount > 0 && <span className="tabular-nums opacity-70">{scoredCount}</span>}
              </button>
            );
          })}
        </div>
        {legend && <div className="flex shrink-0 items-center gap-2 border-l border-border pl-2">{legend}</div>}
        <SlideButton direction={1} disabled={!view.right} onClick={() => slide(1)} />
      </div>}
      {q.length > 0 && <p role="status" className="m-0 border-b border-border px-3 py-1.5 text-xs text-muted-foreground tabular-nums">{matched > 0 ? t("{n}개 일치", { n: matched }) : t("일치하는 기법이 없습니다")}</p>}

      <div className="relative">
        {view.left && <span className="pointer-events-none absolute inset-y-0 left-0 z-20 w-8 bg-linear-to-r from-card to-transparent" aria-hidden />}
        {view.right && <span className="pointer-events-none absolute inset-y-0 right-0 z-20 w-8 bg-linear-to-l from-card to-transparent" aria-hidden />}
      <div ref={scroller} onScroll={measure} className="snap-x overflow-x-auto scroll-smooth">
      <div className="flex min-w-max items-stretch divide-x divide-border">
        {columns.map(({ tactic, rows }) => (
          <div key={tactic.id} className="flex shrink-0 snap-start flex-col" style={{ width: COL_W }}>
            <div className="flex items-baseline justify-between gap-1 border-b border-border bg-secondary/70 px-2 py-1.5">
              <span className="truncate text-sm font-medium leading-tight">{tacticLabel(tactic, getLang() === "en")}</span>
              <span className={cn("shrink-0 text-xs tabular-nums", rows.some((technique) => layer.cells.has(technique.id)) ? "font-medium" : "text-muted-foreground")} title={t("이 전술에서 사용된 기법")}>{rows.filter((technique) => layer.cells.has(technique.id)).length}</span>
            </div>
            <div className="flex flex-col gap-1 p-1.5">
              {rows.map((technique) => {
                const cell = layer.cells.get(technique.id);
                const color = cellColor(layer, technique.id);
                const scored = Boolean(cell);
                const subs = SUBTECHNIQUES[technique.id] ?? [];
                const isOpen = expanded.has(technique.id);
                const dim = q.length > 0 && !isMatch(technique, q);
                const selected = technique.id === selectedId;
                return (
                  <div key={technique.id} className={cn("flex flex-col gap-1", dim ? "opacity-25" : "opacity-100")}>
                    <div
                      style={color ? { backgroundColor: color, color: textOn(color), borderColor: layer.id === "prevention" && cell?.score === 0 ? "var(--border)" : color, borderStyle: layer.id === "prevention" && cell?.score === 0 ? "dashed" : undefined } : undefined}
                      className={cn(
                        "flex items-stretch overflow-hidden rounded border transition-shadow",
                        scored ? "border-transparent" : "border-border bg-card",
                        selected ? "ring-2 ring-foreground/70" : "hover:shadow-sm",
                      )}
                    >
                      <HoverCard asChild className="max-w-72 whitespace-normal text-left text-xs" content={
                        <div className="flex flex-col gap-1">
                          <span><b className="font-medium">{technique.name}</b> <span className="font-mono opacity-70">{technique.id}</span></span>
                          {cell?.comment && <span className="opacity-80">{cell.comment}</span>}
                          {(cell?.runIds ?? []).slice(0, 5).map((runId) => {
                            const run = runsById?.get(runId);
                            return run ? <span key={runId} className="flex items-center gap-1.5"><span className="grid size-3.5 place-items-center" aria-hidden>{run.goal ? <i className={cn("block", VERDICT_SHAPE.goal)} /> : <i className="block size-2 rounded-full border border-current opacity-60" />}</span><span className="min-w-0 truncate">{run.scenarioTitle || run.scenario} · {run.model}</span></span> : null;
                          })}
                          {(cell?.runIds?.length ?? 0) > 5 && <span className="opacity-70">{t("외 {n}개", { n: (cell?.runIds?.length ?? 0) - 5 })}</span>}
                        </div>
                      }>
                      <button type="button" onClick={() => onSelect(technique.id)} aria-pressed={selected} className="flex min-h-[2.75rem] min-w-0 flex-1 flex-col justify-center gap-0.5 border-0 bg-transparent px-2 py-1.5 text-left shadow-none">
                        <span className="line-clamp-2 w-full text-xs font-medium leading-snug">{technique.name}</span>
                        <span className="flex items-center justify-between gap-1">
                          <span className="font-mono text-xs tabular-nums opacity-60">{technique.id}</span>
                          {cell?.score != null && (
                            <span className="min-w-5 rounded-full bg-black/15 px-1.5 text-center text-xs font-medium tabular-nums" style={{ color: color ? textOn(color) : undefined }}>
                              {layer.kind === "flow" ? cell.score : `${cell.score}${layer.scoreUnit ?? ""}`}
                            </span>
                          )}
                        </span>
                      </button>
                      </HoverCard>
                      {subs.length > 0 && (
                        <button type="button" onClick={() => toggle(technique.id)} aria-expanded={isOpen} aria-label={`${technique.name} · ${t("하위 기법")}`} title={t("하위 기법 {n}개", { n: subs.length })} className="flex w-6 shrink-0 items-center justify-center self-stretch border-0 border-l border-current/20 bg-black/5 shadow-none hover:bg-black/15">
                          {isOpen ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
                        </button>
                      )}
                    </div>
                    {isOpen && subs.length > 0 && (
                      <div className="ml-2 flex flex-col gap-0.5 border-l-2 border-border pl-1.5">
                        {subs.map((sub) => {
                          const subColor = cellColor(layer, sub.id);
                          return (
                            <a
                              key={sub.id}
                                                            href={attackUrl(sub.id)}
                              target="_blank"
                              rel="noreferrer"
                              style={subColor ? { backgroundColor: subColor, color: textOn(subColor) } : undefined}
                              className={cn("flex items-center gap-1.5 rounded border border-border/60 px-1.5 py-1 no-underline", !subColor && "bg-card hover:bg-secondary")}
                            >
                              <span className="font-mono text-xs tabular-nums opacity-70">.{sub.id.split(".")[1]}</span>
                              <span className="truncate text-xs leading-tight">{sub.name}</span>
                            </a>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
      </div>
      </div>
    </div>
  );
}

function SlideButton({ direction, disabled, onClick }: { direction: 1 | -1; disabled: boolean; onClick: () => void }) {
  const Icon = direction < 0 ? ChevronLeft : ChevronRight;
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={direction < 0 ? t("이전 전술") : t("다음 전술")}
      className="grid size-7 shrink-0 place-items-center rounded-md border border-border bg-card text-foreground shadow-none transition-colors hover:bg-accent disabled:opacity-30"
    >
      <Icon className="size-4" />
    </button>
  );
}
