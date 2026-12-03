import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Maximize2, Minus, Plus } from "lucide-react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { useDark } from "../../../lib/graphCanvas.ts";
import { GROUP_ICON, groupLabel, groupTint } from "./groupMeta.tsx";
import { CARD, groupAssets, groupOf, layoutGroups, orderGroups } from "./groups.ts";
import type { TopologyAsset, TopologyLink } from "./topology.ts";

export type SceneMode = "2d" | "3d";
type View = { x: number; y: number; k: number };

/** The floor is tilted back and turned a quarter-eighth; 2D is the same floor laid flat. */
const TILT = { "2d": { x: 0, z: 0 }, "3d": { x: 56, z: -45 } } as const;
const MARGIN = 480;
const ICON_CENTER = 32;
const EASE = "cubic-bezier(.4,0,.2,1)";
const BUTTON = "grid size-8 place-items-center rounded-md border-0 bg-transparent text-muted-foreground shadow-none outline-none transition-colors hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring";

type Props = { assets: TopologyAsset[]; links: TopologyLink[]; mode: SceneMode; selectedId: string | null; matches: Set<string> | null; fitSignal: number; onSelect: (id: string | null) => void };

/** How large the floor looks once tilted, so the view can be fitted to either mode. */
function projected(width: number, height: number, mode: SceneMode) {
  const { x, z } = TILT[mode];
  const rz = (z * Math.PI) / 180;
  const squash = Math.cos((x * Math.PI) / 180);
  const xs: number[] = [];
  const ys: number[] = [];
  for (const [cx, cy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]] as const) {
    const px = (cx * width) / 2;
    const py = (cy * height) / 2;
    xs.push(px * Math.cos(rz) - py * Math.sin(rz));
    ys.push((px * Math.sin(rz) + py * Math.cos(rz)) * squash);
  }
  return { width: Math.max(...xs) - Math.min(...xs), height: Math.max(...ys) - Math.min(...ys) };
}

/**
 * The environment as one scene: every group a coloured plate on a gridded floor, every asset an icon with its name on its plate, every link a line between two
 * assets. 2D and 3D are the same scene, seen flat or seen from above at an angle, and the change between them is the floor turning.
 */
export function TopologyScene({ assets, links, mode, selectedId, matches, fitSignal, onSelect }: Props) {
  const dark = useDark();
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ x: 0, y: 0, k: 1 });
  const [smooth, setSmooth] = useState(false);
  const plates = useMemo(() => layoutGroups(orderGroups(groupAssets(assets), links)), [assets, links]);
  const width = Math.max(1, ...plates.map((plate) => plate.x + plate.width));
  const height = Math.max(1, ...plates.map((plate) => plate.y + plate.height));
  const centres = useMemo(() => {
    const map = new Map<string, { x: number; y: number }>();
    for (const plate of plates) for (const card of plate.cards) map.set(card.id, { x: plate.x + card.x + CARD.width / 2, y: plate.y + card.y + ICON_CENTER });
    return map;
  }, [plates]);
  const byId = useMemo(() => new Map(assets.map((asset) => [asset.id, asset])), [assets]);
  const shape = assets.map((asset) => asset.id).join("|");
  const drawn = useMemo(() => {
    const seen = new Set<string>();
    const pairs = new Set(links.map((link) => `${link.from_asset_id}>${link.to_asset_id}`));
    return links.flatMap((link) => {
      const key = [link.from_asset_id, link.to_asset_id].sort().join("|");
      if (seen.has(key)) return [];
      seen.add(key);
      return [{ link, both: pairs.has(`${link.to_asset_id}>${link.from_asset_id}`) }];
    });
  }, [links]);

  const fit = useCallback(() => {
    const element = box.current;
    if (!element) return;
    const size = projected(width + 40, height + 40, mode);
    const k = Math.min((element.clientWidth - 56) / size.width, (element.clientHeight - 56) / size.height, 1.4);
    setView({ x: 0, y: 0, k: Math.max(0.25, k) });
  }, [width, height, mode]);
  // Turning the floor, or asking for the whole scene, glides; dragging and the wheel follow the hand with no delay.
  useLayoutEffect(() => { setSmooth(true); fit(); const timer = window.setTimeout(() => setSmooth(false), 760); return () => window.clearTimeout(timer); }, [fit, shape, fitSignal]);

  const drag = useRef<{ x: number; y: number; origin: View; moved: boolean } | null>(null);
  const onPointerDown = (event: React.PointerEvent) => { drag.current = { x: event.clientX, y: event.clientY, origin: view, moved: false }; };
  const onPointerMove = (event: React.PointerEvent) => {
    const state = drag.current;
    if (!state) return;
    const dx = event.clientX - state.x;
    const dy = event.clientY - state.y;
    if (!state.moved && Math.hypot(dx, dy) < 4) return;
    if (!state.moved) { state.moved = true; setSmooth(false); box.current?.setPointerCapture(event.pointerId); }
    setView({ ...state.origin, x: state.origin.x + dx, y: state.origin.y + dy });
  };
  const onPointerUp = (event: React.PointerEvent) => {
    const state = drag.current;
    drag.current = null;
    if (state && !state.moved && !(event.target as HTMLElement).closest("[data-asset]")) onSelect(null);
  };
  const zoom = useCallback((factor: number, at?: { x: number; y: number }) => {
    setSmooth(false);
    setView((current) => {
      const k = Math.min(2.4, Math.max(0.2, current.k * factor));
      const p = at ?? { x: 0, y: 0 };
      return { k, x: p.x - ((p.x - current.x) * k) / current.k, y: p.y - ((p.y - current.y) * k) / current.k };
    });
  }, []);
  useEffect(() => {
    const element = box.current;
    if (!element) return undefined;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const rect = element.getBoundingClientRect();
      zoom(Math.exp(-event.deltaY * 0.0015), { x: event.clientX - rect.left - rect.width / 2, y: event.clientY - rect.top - rect.height / 2 });
    };
    element.addEventListener("wheel", onWheel, { passive: false });
    return () => element.removeEventListener("wheel", onWheel);
  }, [zoom]);

  const tilt = TILT[mode];
  const turn = `rotateX(${tilt.x}deg) rotateZ(${tilt.z}deg)`;
  const upright = `rotateZ(${-tilt.z}deg) rotateX(${-tilt.x}deg)`;
  const glide = `transform 720ms ${EASE}`;
  const flat = "[transform-style:preserve-3d]";

  return (
    <div ref={box} className="relative h-full w-full cursor-grab touch-none select-none overflow-hidden bg-background active:cursor-grabbing" style={{ perspective: "2400px" }} onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} role="region" aria-label={t("자산 그래프")}>
      <div className={cn("absolute left-1/2 top-1/2", flat)} style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.k})`, transition: smooth ? glide : "none" }}>
        <div className={cn("absolute motion-reduce:!transition-none", flat)} style={{ width: width + MARGIN * 2, height: height + MARGIN * 2, left: -(width / 2 + MARGIN), top: -(height / 2 + MARGIN), transform: turn, transition: glide }}>
          <div className="pointer-events-none absolute inset-0" style={{ backgroundImage: "linear-gradient(color-mix(in oklab, var(--foreground) 7%, transparent) 1px, transparent 1px), linear-gradient(90deg, color-mix(in oklab, var(--foreground) 7%, transparent) 1px, transparent 1px)", backgroundSize: "48px 48px" }} />
          <div className={cn("absolute", flat)} style={{ left: MARGIN, top: MARGIN, width, height }}>
            {plates.map((plate) => {
              const tint = groupTint(plate.id, dark);
              return (
                <div key={plate.id} className={cn("absolute rounded-md border", flat)} style={{ left: plate.x, top: plate.y, width: plate.width, height: plate.height, background: tint.fill, borderColor: tint.edge }}>
                  <span className="absolute bottom-3 left-4 flex items-baseline gap-1.5 whitespace-nowrap text-xs text-muted-foreground">{groupLabel(plate.id)}<span className="tabular-nums">{plate.cards.length}</span></span>
                  {plate.cards.map((card) => {
                    const asset = byId.get(card.id)!;
                    const Icon = GROUP_ICON[groupOf(asset)];
                    const selected = asset.id === selectedId;
                    return (
                      <div key={asset.id} className={cn("absolute flex justify-center", flat)} style={{ left: card.x, top: card.y, width: CARD.width, height: CARD.height }}>
                        <button type="button" data-asset={asset.id} aria-pressed={selected} aria-label={asset.name} onClick={() => onSelect(asset.id)} onPointerDown={(event) => event.stopPropagation()}
                          className={cn("group relative flex flex-col items-center gap-1 border-0 bg-transparent p-0 shadow-none outline-none", matches !== null && !matches.has(asset.id) && "opacity-30")}
                          style={{ transform: upright, transformOrigin: "50% 78%", transition: glide }}>
                          <span className={cn("grid size-10 place-items-center rounded-lg border bg-card text-foreground transition-colors", selected ? "border-primary ring-2 ring-primary" : "border-border group-hover:border-foreground/40 group-focus-visible:ring-2 group-focus-visible:ring-ring")}><Icon className="size-5" strokeWidth={1.5} aria-hidden /></span>
                          <span className={cn("max-w-[124px] truncate rounded px-2 py-0.5 text-xs font-medium", selected ? "bg-primary text-primary-foreground" : "text-foreground")}>{asset.name}</span>
                          {(asset.address || selected) && <span className={cn("absolute left-1/2 top-full z-10 mt-1 max-w-[200px] -translate-x-1/2 truncate whitespace-nowrap rounded border border-border bg-card px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground", selected ? "block" : "hidden group-hover:block group-focus-visible:block")}>{asset.address || asset.asset_type}</span>}
                        </button>
                      </div>
                    );
                  })}
                </div>
              );
            })}
            <svg className="pointer-events-none absolute left-0 top-0 overflow-visible" width={width} height={height} aria-hidden>
              <defs><marker id="topology-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 1 L9 5 L0 9z" fill="context-stroke" /></marker></defs>
              {drawn.map(({ link, both }) => {
                const from = centres.get(link.from_asset_id);
                const to = centres.get(link.to_asset_id);
                if (!from || !to) return null;
                const length = Math.hypot(to.x - from.x, to.y - from.y) || 1;
                const ux = (to.x - from.x) / length;
                const uy = (to.y - from.y) / length;
                const related = selectedId !== null && (link.from_asset_id === selectedId || link.to_asset_id === selectedId);
                // A link bows to one side in proportion to its length, so lines between non-neighbours pass beside the assets in between.
                const bow = Math.min(90, length * 0.22);
                const x1 = from.x + ux * 26;
                const y1 = from.y + uy * 26;
                const x2 = to.x - ux * 26;
                const y2 = to.y - uy * 26;
                return <path key={link.id} d={`M ${x1} ${y1} Q ${(x1 + x2) / 2 - uy * bow} ${(y1 + y2) / 2 + ux * bow} ${x2} ${y2}`} fill="none" markerEnd="url(#topology-arrow)" markerStart={both ? "url(#topology-arrow)" : undefined} strokeWidth={related ? 2 : 1.25} strokeLinecap="round" style={{ stroke: related ? "var(--primary)" : "var(--muted-foreground)", opacity: selectedId === null ? 0.4 : related ? 1 : 0.1 }} />;
              })}
            </svg>
          </div>
        </div>
      </div>
      <div className="absolute bottom-3 left-3 z-10 flex items-center gap-0.5 rounded-lg border border-border bg-card p-0.5" onPointerDown={(event) => event.stopPropagation()}>
        <button type="button" className={BUTTON} aria-label={t("그래프 확대")} onClick={() => zoom(1.25)}><Plus className="size-4" strokeWidth={1.5} aria-hidden /></button>
        <button type="button" className={BUTTON} aria-label={t("그래프 축소")} onClick={() => zoom(0.8)}><Minus className="size-4" strokeWidth={1.5} aria-hidden /></button>
        <button type="button" className={BUTTON} aria-label={t("전체 맞춤")} title={t("전체 맞춤")} onClick={() => { setSmooth(true); fit(); window.setTimeout(() => setSmooth(false), 760); }}><Maximize2 className="size-4" strokeWidth={1.5} aria-hidden /></button>
      </div>
      <p className="pointer-events-none absolute bottom-3 right-4 z-10 m-0 text-xs text-muted-foreground">{t("드래그: 이동 · 휠: 확대·축소 · 클릭: 선택")}</p>
    </div>
  );
}
