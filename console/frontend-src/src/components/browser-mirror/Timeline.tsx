import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { clock, type TraceAction } from "./traceModel";

export type TimeWindow = { start: number; end: number };

const MIN_GAP = 64;
const DRAG_PIXELS = 4;
const KIND_COLOR = { ok: "bg-muted-foreground", failed: "bg-destructive-solid", canary: "bg-warning-solid" } as const;
const kindOf = (action: TraceAction) => (!action.ok ? "failed" : action.canary ? "canary" : "ok");

/** Where the ruler puts its labels: a round step (1, 2 or 5 of a power of ten) so that two labels are never closer than MIN_GAP pixels. */
function dividers(width: number, span: number) {
  if (width <= 0 || span <= 0) return [];
  let step = 10 ** Math.ceil(Math.log10(span / (width / MIN_GAP)));
  const pixelsPerSecond = width / span;
  if (step * pixelsPerSecond >= 5 * MIN_GAP) step /= 5;
  if (step * pixelsPerSecond >= 2 * MIN_GAP) step /= 2;
  const marks: number[] = [];
  for (let time = 0; time * pixelsPerSecond < width - MIN_GAP / 2; time += step) marks.push(Number(time.toFixed(6)));
  return marks;
}

/**
 * The Run along one time axis, as the Playwright trace viewer's timeline: a ruler, a film strip of what the page looked like after each
 * action, the playhead. A click moves the playhead; dragging selects a stretch of time, which the action list and the network tab then
 * follow; a double click clears it. The arrow keys step a second.
 */
export function Timeline({ span, time, actions, selected, window: stretch, onSeek, onWindow, pictureOf }: {
  span: number;
  time: number;
  actions: TraceAction[];
  selected: number;
  window: TimeWindow | null;
  onSeek: (seconds: number) => void;
  onWindow: (window: TimeWindow | null) => void;
  pictureOf: (action: TraceAction) => string | undefined;
}) {
  const track = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [hover, setHover] = useState<number | null>(null);
  const [drag, setDrag] = useState<{ from: number; to: number } | null>(null);
  const press = useRef<{ x: number; at: number } | null>(null);

  useEffect(() => {
    const element = track.current;
    if (!element) return;
    const measure = () => setWidth(element.getBoundingClientRect().width);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const secondsAt = (clientX: number) => {
    const rect = track.current?.getBoundingClientRect();
    return rect && rect.width ? Math.max(0, Math.min(span, ((clientX - rect.left) / rect.width) * span)) : 0;
  };
  const percent = (seconds: number) => `${Math.max(0, Math.min(100, (seconds / span) * 100))}%`;
  const shown = drag ? { start: Math.min(drag.from, drag.to), end: Math.max(drag.from, drag.to) } : stretch;

  const onPointerDown = (event: PointerEvent) => {
    event.currentTarget.setPointerCapture(event.pointerId);
    press.current = { x: event.clientX, at: secondsAt(event.clientX) };
  };
  const onPointerMove = (event: PointerEvent) => {
    setHover(secondsAt(event.clientX));
    const down = press.current;
    if (down && (drag || Math.abs(event.clientX - down.x) > DRAG_PIXELS)) setDrag({ from: down.at, to: secondsAt(event.clientX) });
  };
  const onPointerUp = (event: PointerEvent) => {
    const down = press.current;
    press.current = null;
    if (!down) return;
    if (drag && drag.from !== drag.to) onWindow({ start: Math.min(drag.from, drag.to), end: Math.max(drag.from, drag.to) });
    else onSeek(secondsAt(event.clientX));
    setDrag(null);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const target = event.key === "ArrowLeft" ? time - 1 : event.key === "ArrowRight" ? time + 1 : event.key === "Home" ? 0 : event.key === "End" ? span : null;
    if (target == null) return;
    event.preventDefault();
    onSeek(Math.max(0, Math.min(span, target)));
  };

  const strip = actions.map((action, index) => ({ action, index, end: actions[index + 1]?.start ?? span, picture: pictureOf(action) })).filter((item) => item.picture);
  return (
    <div
      ref={track}
      role="slider"
      tabIndex={0}
      aria-label={t("재생 위치")}
      aria-valuemin={0}
      aria-valuemax={span}
      aria-valuenow={time}
      aria-valuetext={`${clock(time)} / ${clock(span)}`}
      className="relative h-[88px] w-full cursor-col-resize touch-none select-none overflow-hidden rounded-lg border border-border bg-card outline-none focus-visible:ring-2 focus-visible:ring-ring"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerLeave={() => setHover(null)}
      onDoubleClick={() => onWindow(null)}
      onKeyDown={onKeyDown}
    >
      {dividers(width, span).map((mark) => (
        <div key={mark} className="pointer-events-none absolute inset-y-0 border-l border-border" style={{ left: percent(mark) }}>
          <span className="absolute left-1 top-0.5 font-mono text-xs tabular-nums text-muted-foreground">{clock(mark)}</span>
        </div>
      ))}
      <div className="pointer-events-none absolute inset-x-0 bottom-0 top-5 overflow-hidden border-t border-border bg-secondary/60">
        {strip.map(({ action, index, end, picture }) => (
          <img
            key={index}
            src={picture}
            alt=""
            draggable={false}
            className={cn("absolute inset-y-0 h-full border-r border-border object-cover object-left-top", index === selected ? "opacity-100" : "opacity-80")}
            style={{ left: percent(action.start), width: `calc(${percent(end)} - ${percent(action.start)})` }}
          />
        ))}
        {actions.map((action, index) => (
          <i key={index} className={cn("absolute bottom-0 h-1.5 w-0.5", KIND_COLOR[kindOf(action)], index === selected && "h-2.5 w-[3px]")} style={{ left: percent(action.start) }} />
        ))}
      </div>
      {shown && (
        <>
          <div className="pointer-events-none absolute inset-y-0 left-0 top-5 bg-background/70" style={{ width: percent(shown.start) }} />
          <div className="pointer-events-none absolute inset-y-0 right-0 top-5 bg-background/70" style={{ width: `calc(100% - ${percent(shown.end)})` }} />
          <div className="pointer-events-none absolute inset-y-0 border-x-2 border-primary" style={{ left: percent(shown.start), width: `calc(${percent(shown.end)} - ${percent(shown.start)})` }} />
        </>
      )}
      {hover != null && !drag && (
        <div className="pointer-events-none absolute inset-y-0 border-l border-dashed border-muted-foreground/60" style={{ left: percent(hover) }}>
          <span className="absolute left-1 top-5 rounded bg-foreground px-1 font-mono text-xs tabular-nums text-background">{clock(hover)}</span>
        </div>
      )}
      <div className="pointer-events-none absolute inset-y-0 w-px bg-primary" style={{ left: percent(time) }}>
        <span className="absolute -left-[5px] top-0 size-[11px] rounded-b-full bg-primary" />
      </div>
    </div>
  );
}
