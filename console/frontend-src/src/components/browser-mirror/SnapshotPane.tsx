import { useEffect, useRef, useState, type ComponentProps, type RefObject } from "react";
import { t } from "@/i18n";
import { Segmented } from "@/components/ui/segmented";
import type { TraceAction } from "./traceModel";

export type SnapshotTab = "action" | "capture" | "before" | "after";
const BAR = 34;
const DEFAULT_RATIO = 16 / 9;

/** An image that says so when it cannot be loaded. */
function Picture({ src, alt }: { src: string; alt: string }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [src]);
  return broken
    ? <span className="grid size-full place-items-center bg-background text-sm text-muted-foreground">{t("이 캡처를 불러오지 못했습니다.")}</span>
    : <img src={src} alt={alt} onError={() => setBroken(true)} className="block size-full bg-background object-contain" />;
}

/**
 * The page as it was at the selected action, in a browser frame, as the trace viewer's snapshot tab: Action is the recording at that moment,
 * Capture the picture taken after it, Before and After the pictures around it where the runner kept them. The click is marked where the
 * agent clicked.
 */
export function SnapshotPane({ action, url, ratio, tab, onTab, recording, picture }: {
  action: TraceAction | undefined;
  /** The address the page was at: this action's, or the last one any action had. */
  url: string;
  ratio?: number;
  tab: SnapshotTab;
  onTab: (tab: SnapshotTab) => void;
  /** The recording element's props, or null when the Run has no recording. */
  recording: (ComponentProps<"video"> & { ref: RefObject<HTMLVideoElement | null> }) | null;
  picture: (file: string, kind: "album" | "raw") => string;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState({ width: 0, height: 0 });
  useEffect(() => {
    const element = stage.current;
    if (!element) return;
    const measure = () => setRoom({ width: element.clientWidth, height: element.clientHeight });
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const shape = ratio ?? DEFAULT_RATIO;
  const width = Math.max(0, Math.min(room.width - 24, (room.height - 24 - BAR) * shape));
  const viewport = action?.viewport;
  const pointer = action?.box && viewport && (tab === "action" || tab === "capture")
    ? { left: `${((action.box.x + action.box.width / 2) / viewport.width) * 100}%`, top: `${((action.box.y + action.box.height / 2) / viewport.height) * 100}%` }
    : null;
  const tabs = [
    { value: "action" as const, label: t("액션") },
    { value: "capture" as const, label: t("캡처"), title: t("이 액션 뒤에 찍은 화면") },
    { value: "before" as const, label: t("이전"), title: t("이 액션 직전 화면") },
    { value: "after" as const, label: t("이후"), title: t("이 액션 직후 화면") },
  ];
  const file = tab === "capture" ? action?.capture : tab === "before" ? action?.before : tab === "after" ? action?.after : undefined;
  const missing = tab === "capture" ? t("이 액션 뒤에 찍힌 캡처가 없습니다.") : tab === "action" ? t("이 Run에는 녹화 영상이 없습니다.") : t("이 액션에는 이전/이후 캡처가 없습니다.");

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center border-b border-border px-2 py-1.5">
        <Segmented size="sm" role="tablist" label={t("화면 보기")} value={tab} onChange={onTab} options={tabs} />
      </div>
      <div ref={stage} className="relative flex min-h-0 flex-1 items-center justify-center bg-muted/40">
        <div className="flex flex-col overflow-hidden rounded-lg border border-border bg-background shadow-sm" style={{ width }}>
          <div className="flex shrink-0 items-center gap-2 border-b border-border bg-secondary px-3" style={{ height: BAR }}>
            <span className="min-w-0 flex-1 truncate rounded bg-background px-2 py-0.5 font-mono text-xs text-muted-foreground" title={url}>{url || "—"}</span>
          </div>
          <div className="relative w-full bg-black" style={{ aspectRatio: shape }}>
            {tab === "action" && recording
              ? <video {...recording} className="block size-full bg-black object-contain" playsInline preload="metadata" />
              : file
                ? <Picture src={picture(file, tab === "capture" ? "album" : "raw")} alt={action?.caption ?? ""} />
                : tab === "action" && action?.capture
                  ? <Picture src={picture(action.capture, "album")} alt={action.caption ?? ""} />
                  : <span className="grid size-full place-items-center bg-background px-6 text-center text-sm text-muted-foreground">{missing}</span>}
            {pointer && <span className="pointer-events-none absolute size-5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-destructive-solid/70 shadow" style={pointer} aria-hidden />}
          </div>
        </div>
      </div>
    </div>
  );
}
