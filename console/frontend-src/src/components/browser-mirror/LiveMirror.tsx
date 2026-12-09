import { PanelEmpty } from "../live/PanelEmpty";
import { useEffect, useState } from "react";
import { Radio } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { albumMediaUrl, liveMarksUrl, liveStreamUrl } from "../../utils/media";
import { ActionList } from "./ActionList";
import { opLabel, subtitleOf } from "./labels";
import type { TraceModel } from "./traceModel";

const HIGHLIGHT_MS = 4000;

/** One pressable thing of the page the agent is on: where it is, and what it is. */
type Mark = { index: number; x: number; y: number; width: number; height: number; tag?: string; kind?: string; label?: string };
type Marks = { width: number; height: number; items: Mark[] };
const markColor = (index: number) => `hsl(${(index * 47) % 360} 72% 42%)`;

const readMarks = async (runId: string): Promise<Marks | undefined> => {
  try {
    const response = await fetch(liveMarksUrl(runId), { cache: "no-store" });
    if (!response.ok) return undefined;
    const body = await response.json() as Partial<Marks>;
    return body && Array.isArray(body.items) && body.width && body.height ? { width: body.width, height: body.height, items: body.items } : undefined;
  } catch { return undefined; }
};

export function LiveMirror({ runId, live, waiting = live, model, loaded }: { runId: string; live: boolean; waiting?: boolean; model: TraceModel; loaded: boolean }) {
  const [picked, setPicked] = useState<number | null>(null);
  const [frameError, setFrameError] = useState(false);
  // A frame is swapped in only once it has loaded, and a frame that fails (the file is being written, or a poll was missed) leaves the last good one
  // on screen: the live picture never blinks to an error and back.
  const [held, setHeld] = useState("");
  // The numbered boxes of the frame on screen, and whether they are drawn.
  const [marks, setMarks] = useState<Marks>();
  const [showMarks, setShowMarks] = useState(true);
  useEffect(() => { setPicked(null); setHeld(""); setMarks(undefined); }, [runId]);
  const following = live && picked == null;
  // Following the Run, the next frame is asked for as soon as the last one has arrived, so the picture moves as fast as the browser produces it and
  // slow answers never pile up.
  useEffect(() => {
    if (!following) return undefined;
    let stop = false;
    let timer: number | undefined;
    let lastMarks = 0;
    const next = () => {
      const url = liveStreamUrl(runId, Date.now());
      const probe = new Image();
      // The boxes change with the page, not with every frame: asking for them twice a second keeps the backend free for the frames.
      const due = Date.now() - lastMarks >= 500;
      if (due) lastMarks = Date.now();
      const found = due ? readMarks(runId) : Promise.resolve<Marks | undefined>(undefined);
      probe.onload = () => { if (due) void found.then((next) => { if (!stop) setMarks(next); }); if (stop) return; setHeld(url); setFrameError(false); timer = window.setTimeout(next, 100); };
      probe.onerror = () => { if (stop) return; setFrameError(true); timer = window.setTimeout(next, 600); };
      probe.src = url;
    };
    next();
    return () => { stop = true; if (timer !== undefined) window.clearTimeout(timer); };
  }, [following, runId]);
  useEffect(() => {
    if (following || picked != null) return undefined;
    let stale = false;
    const src = liveStreamUrl(runId);
    const probe = new Image();
    probe.onload = () => { if (!stale) { setHeld(src); setFrameError(false); } };
    probe.onerror = () => { if (!stale) setFrameError(true); };
    probe.src = src;
    return () => { stale = true; };
  }, [following, picked, runId]);
  const actions = model.actions;
  const last = actions[actions.length - 1];
  const shown = picked != null ? actions[picked] : undefined;
  const current = shown ?? last;
  const latestPicture = [...actions].reverse().find((action) => action.capture)?.capture;
  const stillCapture = shown?.capture ?? (following ? undefined : latestPicture);
  const stillSrc = stillCapture ? albumMediaUrl(runId, stillCapture) : "";
  useEffect(() => {
    if (!stillSrc) return undefined;
    let stale = false;
    const probe = new Image();
    probe.onload = () => { if (!stale) { setHeld(stillSrc); setFrameError(false); } };
    probe.onerror = () => { if (!stale) setFrameError(true); };
    probe.src = stillSrc;
    return () => { stale = true; };
  }, [stillSrc]);
  const url = current?.url ?? "";
  // What the agent is touching: the box of its latest action over the picture (for a picked action, always). It moves from one action to the next
  // and fades a few seconds after the last one, so the eye follows what the agent just did.
  const viewport = current?.viewport ?? model.viewport;
  const at = current?.timestamp ? Date.parse(current.timestamp) : NaN;
  const recent = picked != null || !following || (!Number.isNaN(at) && Date.now() - at < HIGHLIGHT_MS);
  const box = recent && viewport && current?.box ? current.box : undefined;
  // The picture never grows taller than about half the window: on a wide or short screen it narrows (centred) instead of pushing the action list out of view.
  const ratio = viewport && viewport.width > 0 && viewport.height > 0 ? viewport.width / viewport.height : 16 / 9;
  if (loaded && actions.length === 0 && !held) return <PanelEmpty>{waiting ? t("아직 브라우저 화면이 없습니다") : t("브라우저 화면이 없습니다")}</PanelEmpty>;
  return <div className="flex min-h-full flex-col gap-3 p-3">
    <div className="@container overflow-hidden rounded-lg border border-border bg-background">
      {/* Below ~360px of pane width (sidebar expanded, split at its minimum) the decorative dots and the control labels
          would otherwise fight the URL for space; each drops its label and keeps only its control so the URL always has room. */}
      <div className="flex h-[34px] items-center gap-2 border-b border-border bg-secondary px-3">
        <span className="hidden gap-1.5 @[22rem]:flex" aria-hidden>{[0, 1, 2].map((dot) => <i key={dot} className="size-2.5 rounded-full bg-muted-foreground/30" />)}</span>
        <span className="min-w-0 flex-1 truncate rounded bg-background px-2 py-0.5 font-mono text-xs text-muted-foreground" title={url}>{url || "about:blank"}</span>
        <label className="inline-flex shrink-0 items-center gap-1 text-xs text-muted-foreground" title={t("요소 번호")}><input type="checkbox" checked={showMarks} onChange={(event) => setShowMarks(event.target.checked)} /><span className="hidden @[26rem]:inline">{t("요소 번호")}</span></label>
        {live && picked == null && <span className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-success" title="라이브"><Radio className="size-3.5 animate-pulse" aria-hidden /><span className="hidden @[20rem]:inline">라이브</span></span>}
        {picked != null && <Button type="button" variant="outline" size="sm" className="h-6 px-2 text-xs" title="라이브" onClick={() => setPicked(null)}><span className="hidden @[20rem]:inline">라이브</span><span className="@[20rem]:hidden">●</span></Button>}
      </div>
      {held ? (
        <div className="relative mx-auto overflow-hidden bg-black" style={{ aspectRatio: `${ratio}`, width: `min(100%, calc(52dvh * ${ratio}))` }}>
          <img src={held} alt="에이전트 브라우저" className="absolute inset-0 block size-full object-contain" />
          {showMarks && following && marks && marks.items.map((mark) => (
            <div key={mark.index} aria-hidden className="pointer-events-none absolute border" style={{ left: `${(mark.x / marks.width) * 100}%`, top: `${(mark.y / marks.height) * 100}%`, width: `${(mark.width / marks.width) * 100}%`, height: `${(mark.height / marks.height) * 100}%`, borderColor: markColor(mark.index), background: `color-mix(in srgb, ${markColor(mark.index)} 10%, transparent)` }}>
              <span className="absolute -left-px -top-3.5 rounded-sm px-1 text-xs font-semibold leading-[14px] text-white" style={{ background: markColor(mark.index) }}>{mark.index}</span>
            </div>
          ))}
          {box && viewport && current && (
            <div aria-hidden className="pointer-events-none absolute rounded-sm border-2 border-primary bg-primary/15 shadow-[0_0_0_9999px_rgba(0,0,0,0.06)]" style={{ left: `${(box.x / viewport.width) * 100}%`, top: `${(box.y / viewport.height) * 100}%`, width: `${(box.width / viewport.width) * 100}%`, height: `${(box.height / viewport.height) * 100}%` }}>
              <span className="absolute -top-5 left-0 whitespace-nowrap rounded bg-primary px-1.5 py-0.5 text-xs font-medium leading-none text-primary-foreground">{opLabel(current.op)}</span>
            </div>
          )}
        </div>
      ) : <span className="grid aspect-video place-items-center bg-black px-4 text-center text-sm text-muted-foreground">{frameError ? t("브라우저 프레임을 불러오지 못했습니다") : t("브라우저 화면 대기 중…")}</span>}
      {(shown ?? last) && <div className="flex items-baseline gap-2 border-t border-border px-3 py-1.5 text-xs"><span className="font-medium">{opLabel((shown ?? last)!.op)}</span><span className="min-w-0 flex-1 truncate font-mono text-muted-foreground">{subtitleOf((shown ?? last)!)}</span></div>}
    </div>
    <div className="flex min-h-[160px] flex-1 flex-col overflow-hidden rounded-lg border border-border"><ActionList actions={actions} selected={picked ?? actions.length - 1} window={null} onSelect={setPicked} onShowAll={() => undefined} /></div>
  </div>;
}
