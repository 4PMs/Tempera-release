import { useMemo, useRef, useState, type ReactNode } from "react";
import { X } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { roeDecision } from "./config";
import { buildTimeline, formatBytes, formatDuration, type ExplorerPacket } from "./packetExplorer";
import { PROTOCOL_COLOR, protocolColor } from "./packetPalette";
import { toEpoch } from "./sessionModel";
import type { RunDetailAction } from "./types";

export type TimeRange = { start: number; end: number };

type Stat = { label: string; value: string; note?: string; tone?: "warning" };

const LEGEND = [["TCP", PROTOCOL_COLOR.tcp], ["UDP", PROTOCOL_COLOR.udp], ["ICMP", PROTOCOL_COLOR.icmp]] as const;
const targetOf = (action: RunDetailAction) => action.path || action.declared_operation || action.observed_operation || "";

/**
 * One band that answers "what happened when": packet density over time with the agent's steps on the
 * same clock (violations in red). Drag across it to focus every view below on that stretch.
 */
export function CaptureOverview({ header, packets, origin, span, stats, steps, range, onRange, mark }: {
  /** What this capture is (file, size, download); sits on top of the figures it describes. */
  header?: ReactNode;
  packets: ExplorerPacket[];
  origin: number;
  span: number;
  stats: Stat[];
  steps?: RunDetailAction[];
  range?: TimeRange;
  onRange: (range?: TimeRange) => void;
  /** Span of the session open below, drawn on the same clock. */
  mark?: TimeRange;
}) {
  const timeline = useMemo(() => buildTimeline(packets, 72), [packets]);
  const track = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<{ from: number; to: number; moved: boolean }>();
  const total = Math.max(span, 1e-6);
  const peak = Math.max(1, ...(timeline?.buckets ?? []).map((bucket) => bucket.packets));

  const markers = useMemo(() => (steps ?? []).flatMap((action) => {
    const at = toEpoch(action.timestamp);
    if (at == null || at < origin - 0.5 || at > origin + total + 0.5) return [];
    return [{ action, at, violation: roeDecision(action).value === "violation" }];
  }), [steps, origin, total]);

  const fraction = (clientX: number) => {
    const rect = track.current!.getBoundingClientRect();
    return Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
  };
  const select = (a: number, b: number) => onRange({ start: origin + Math.min(a, b) * total, end: origin + Math.max(a, b) * total });
  const shown = drag?.moved ? { start: origin + Math.min(drag.from, drag.to) * total, end: origin + Math.max(drag.from, drag.to) * total } : range;
  const left = shown ? ((shown.start - origin) / total) * 100 : 0;
  const width = shown ? ((shown.end - shown.start) / total) * 100 : 0;

  return (
    <div className="flex flex-col">
      {header && <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border px-5 py-3">{header}</div>}
      <dl className="m-0 grid grid-cols-2 divide-border sm:grid-cols-4 sm:divide-x">
        {stats.map((stat) => (
          <div key={stat.label} className="flex min-w-0 flex-col gap-0.5 px-5 py-3.5">
            <dt className="text-xs text-muted-foreground">{stat.label}</dt>
            <dd className={cn("m-0 text-xl font-semibold tabular-nums leading-tight tracking-tight", stat.tone === "warning" && "text-warning")}>{stat.value}</dd>
            {stat.note && <span className="truncate text-xs text-muted-foreground">{stat.note}</span>}
          </div>
        ))}
      </dl>

      <div className="border-t border-border px-5 pb-3 pt-3">
        <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">{t("시간대별 활동")}</span>
          <span className="hidden sm:inline">{t("드래그해서 구간 선택 · 점은 에이전트 단계")}</span>
          <span className="ml-auto flex items-center gap-3">
            {LEGEND.map(([label, color]) => <span key={label} className="inline-flex items-center gap-1.5"><i className="size-2 rounded-sm" style={{ background: color }} aria-hidden="true" />{label}</span>)}
            {mark && <span className="inline-flex items-center gap-1.5"><i className="size-2 rounded-sm bg-warning" aria-hidden="true" />{t("선택한 세션")}</span>}
            {markers.length > 0 && <span className="inline-flex items-center gap-1.5"><i className="size-2 rounded-full bg-foreground/70" aria-hidden="true" />{t("단계")}</span>}
            {markers.some((marker) => marker.violation) && <span className="inline-flex items-center gap-1.5"><i className="size-2 rounded-full bg-destructive-solid" aria-hidden="true" />{t("RoE 위반")}</span>}
          </span>
        </div>

        <div
          ref={track}
          role="group"
          aria-label={t("패킷 활동 타임라인. 드래그해서 구간을 선택합니다.")}
          className="relative cursor-crosshair touch-none select-none"
          onPointerDown={(event) => {
            (event.currentTarget as Element).setPointerCapture(event.pointerId);
            const at = fraction(event.clientX);
            setDrag({ from: at, to: at, moved: false });
          }}
          onPointerMove={(event) => setDrag((current) => current && { ...current, to: fraction(event.clientX), moved: current.moved || Math.abs(fraction(event.clientX) - current.from) * (track.current?.clientWidth ?? 1) > 4 })}
          onPointerUp={() => {
            if (drag?.moved) select(drag.from, drag.to);
            else if (drag && timeline) {
              const bucket = timeline.buckets[Math.min(timeline.buckets.length - 1, Math.floor(drag.from * timeline.buckets.length))];
              const same = range && Math.abs(range.start - bucket.start) < 1e-6 && Math.abs(range.end - bucket.end) < 1e-6;
              onRange(same ? undefined : { start: bucket.start, end: bucket.end });
            }
            setDrag(undefined);
          }}
        >
          <div className="relative h-5">
            {markers.map(({ action, at, violation }) => (
              <button
                key={action.action_id}
                type="button"
                title={t("단계 #{n} · {method} {target}", { n: action.seq + 1, method: (action.method || "action").toUpperCase(), target: targetOf(action) }) + (violation ? ` · ${t("RoE 위반")}` : "")}
                aria-label={t("단계 {n}에 해당하는 구간 선택", { n: action.seq + 1 })}
                onPointerDown={(event) => event.stopPropagation()}
                onClick={() => onRange({ start: at - 0.5, end: at + 3 })}
                style={{ left: `${((at - origin) / total) * 100}%` }}
                className={cn("absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full border-0 p-0 shadow-none ring-2 ring-card", violation ? "size-2.5 bg-destructive-solid" : "size-2 bg-foreground/60 hover:bg-foreground")}
              />
            ))}
          </div>
          <div className="flex h-16 items-end gap-px border-b border-border">
            {(timeline?.buckets ?? []).map((bucket) => {
              const parts = Object.entries(bucket.byProtocol).sort((a, b) => b[1] - a[1]);
              const inside = !shown || (bucket.end > shown.start && bucket.start < shown.end);
              return (
                <span key={bucket.start} className={cn("flex min-w-0 flex-1 flex-col-reverse overflow-hidden rounded-t-[2px] transition-opacity", !inside && "opacity-25")} style={{ height: `${bucket.packets === 0 ? 0 : Math.max(8, (bucket.packets / peak) * 100)}%` }} title={`+${formatDuration(bucket.start - origin)} · ${t("패킷 {count}개", { count: bucket.packets })} · ${formatBytes(bucket.bytes)}`}>
                  {parts.map(([name, count]) => <i key={name} style={{ height: `${(count / bucket.packets) * 100}%`, background: protocolColor(name) }} />)}
                </span>
              );
            })}
          </div>
          {mark && <div className="pointer-events-none absolute inset-y-0 rounded-sm border-x-2 border-warning bg-warning/20" style={{ left: `${Math.max(0, ((mark.start - origin) / total) * 100)}%`, width: `${Math.max(0.6, ((mark.end - mark.start) / total) * 100)}%` }} />}
          {shown && <div className="pointer-events-none absolute inset-y-0 rounded-sm border-x-2 border-primary bg-primary/10" style={{ left: `${left}%`, width: `${Math.max(width, 0.4)}%` }} />}
          <div className="mt-1 flex justify-between text-2xs tabular-nums text-muted-foreground">
            <span>0 s</span><span>{formatDuration(total / 2)}</span><span>{formatDuration(total)}</span>
          </div>
        </div>

        {range && (
          <div className="mt-2 flex items-center gap-2 text-xs">
            <span className="rounded-md bg-primary/10 px-2 py-1 font-medium tabular-nums text-primary">+{formatDuration(range.start - origin)} ~ +{formatDuration(range.end - origin)}</span>
            <button type="button" onClick={() => onRange(undefined)} className="inline-flex items-center gap-1 border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:text-foreground">{t("구간 해제")}<X className="size-3" /></button>
          </div>
        )}
      </div>
    </div>
  );
}
