import { useEffect, useMemo, useRef, useState } from "react";
import { Maximize2, Minimize2, Pause, Play, SkipBack, SkipForward } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { isActiveRunStatus } from "../../constants/status";
import { albumMediaUrl, rawMediaUrl, runMediaUrl } from "../../utils/media";
import type { PageRun } from "../run-history/types";
import { ActionList } from "./ActionList";
import { DetailTabs } from "./DetailTabs";
import { MetadataView } from "./MetadataView";
import { SnapshotPane, type SnapshotTab } from "./SnapshotPane";
import { Timeline, type TimeWindow } from "./Timeline";
import { actionAt, clock } from "./traceModel";
import { useBrowserTrace } from "./useBrowserTrace";

const SPEEDS = [0.5, 1, 2];

/**
 * The Run's browser, replayed as in the Playwright trace viewer: the timeline across the top with the playback controls, the actions beside
 * the snapshot, and under it the details of the selected action. Dragging on the timeline narrows the actions and the network calls to that stretch.
 */
export function ReplayTab({ run }: { run: PageRun }) {
  const runId = run.run_id;
  const { model, loaded, error } = useBrowserTrace(runId, isActiveRunStatus(run.status));
  const video = useRef<HTMLVideoElement>(null);
  const clockRef = useRef(0);
  const [time, setTime] = useState(0);
  const [length, setLength] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [tab, setTab] = useState<SnapshotTab>("action");
  const [side, setSide] = useState<"actions" | "metadata">("actions");
  const [stretch, setStretch] = useState<TimeWindow | null>(null);
  // Full view: the picture or recording takes the whole area; the action list and the detail tabs step aside.
  const [full, setFull] = useState(false);
  useEffect(() => {
    if (!full) return undefined;
    const close = (event: KeyboardEvent) => { if (event.key === "Escape") setFull(false); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [full]);

  useEffect(() => { clockRef.current = time; }, [time]);
  useEffect(() => {
    // timeupdate arrives a few times a second; while playing, follow the video every frame so the playhead moves smoothly.
    if (!playing) return;
    let frame = 0;
    const follow = () => { if (video.current) setTime(video.current.currentTime); frame = requestAnimationFrame(follow); };
    frame = requestAnimationFrame(follow);
    return () => cancelAnimationFrame(frame);
  }, [playing]);
  useEffect(() => { setTime(0); setPlaying(false); setStretch(null); setTab("action"); }, [runId]);

  const span = model.video && length > 0 ? length : model.span;
  const selected = actionAt(model.actions, time);
  const action = model.actions[selected];
  const url = useMemo(() => {
    for (let index = selected; index >= 0; index -= 1) if (model.actions[index]?.url) return model.actions[index].url as string;
    return "";
  }, [model.actions, selected]);
  const picture = (file: string, kind: "album" | "raw") => (kind === "album" ? albumMediaUrl(runId, file) : rawMediaUrl(runId, file));
  const recordingUrl = model.video ? runMediaUrl(runId, model.video) : "";

  const seekTo = (seconds: number) => {
    const next = Math.max(0, Math.min(span, seconds));
    setTime(next);
    if (video.current) video.current.currentTime = next;
  };
  const select = (index: number) => { const target = model.actions[index]; if (target) seekTo(target.start); };
  const toggle = () => { const player = video.current; if (!player) return; if (player.paused) void player.play(); else player.pause(); };
  const cycleSpeed = () => { const next = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length]; setSpeed(next); if (video.current) video.current.playbackRate = next; };
  const showAll = () => setStretch(null);

  if (!loaded) return <div className="grid gap-3 p-6"><Skeleton className="h-24 w-full" /><Skeleton className="h-80 w-full" /></div>;
  if (model.actions.length === 0) {
    return <div className="p-6"><EmptyState>{error ? t("브라우저 증거를 불러오지 못했습니다") : isActiveRunStatus(run.status) ? t("브라우저 화면 대기 중…") : t("이 Run은 브라우저를 사용하지 않았습니다")}</EmptyState></div>;
  }

  const recording = model.video ? {
    ref: video,
    src: recordingUrl,
    onLoadedMetadata: () => {
      const player = video.current;
      if (!player) return;
      setLength(player.duration);
      player.currentTime = clockRef.current;
      player.playbackRate = speed;
    },
    onTimeUpdate: () => { if (video.current && !video.current.paused) setTime(video.current.currentTime); },
    onPlay: () => setPlaying(true),
    onPause: () => setPlaying(false),
  } : null;

  return (
    <div className="flex h-[calc(100vh-9rem)] min-h-[560px] flex-col gap-2 p-3">
      <div className="flex shrink-0 items-center gap-1">
        <Button type="button" variant="ghost" size="icon" className="size-8" onClick={toggle} disabled={!recording || tab !== "action"} aria-label={playing ? t("일시정지") : t("재생")}>{playing ? <Pause /> : <Play />}</Button>
        <Button type="button" variant="ghost" size="icon" className="size-8" onClick={() => select(selected - 1)} disabled={selected <= 0} aria-label={t("이전 이벤트")}><SkipBack /></Button>
        <Button type="button" variant="ghost" size="icon" className="size-8" onClick={() => select(selected + 1)} disabled={selected >= model.actions.length - 1} aria-label={t("다음 이벤트")}><SkipForward /></Button>
        <span className="ml-2 font-mono text-xs tabular-nums text-muted-foreground">{clock(time)} / {clock(span)}</span>
        <Button type="button" variant="ghost" size="sm" className="ml-auto h-8 font-mono text-xs" onClick={cycleSpeed} disabled={!recording} aria-label={t("재생 속도")}>{speed}x</Button>
        <Button type="button" variant="ghost" size="icon" className="size-8" onClick={() => setFull((value) => !value)} aria-label={full ? t("화면 크게 보기 닫기") : t("화면 크게 보기")} title={full ? t("화면 크게 보기 닫기 (Esc)") : t("화면 크게 보기")}>{full ? <Minimize2 /> : <Maximize2 />}</Button>
      </div>
      <Timeline span={Math.max(span, 1)} time={time} actions={model.actions} selected={selected} window={stretch} onSeek={seekTo} onWindow={setStretch} pictureOf={(item) => (item.capture ? picture(item.capture, "album") : undefined)} />
      <p className="m-0 flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><i className="h-1.5 w-0.5 bg-muted-foreground" aria-hidden />{t("완료")}</span>
        <span className="inline-flex items-center gap-1.5"><i className="h-1.5 w-0.5 bg-destructive-solid" aria-hidden />{t("실패")}</span>
        <span className="inline-flex items-center gap-1.5"><i className="h-1.5 w-0.5 bg-warning-solid" aria-hidden />Canary</span>
        <span className="ml-auto">{t("끌어서 구간을 고르고, 두 번 누르면 해제합니다")}</span>
      </p>
      {full ? <div className="min-h-0 flex-1 overflow-hidden rounded-lg border border-border"><SnapshotPane action={action} url={url} ratio={model.viewport ? model.viewport.width / model.viewport.height : undefined} tab={tab} onTab={setTab} recording={recording} picture={picture} /></div> : <ResizablePanelGroup orientation="vertical" className="min-h-0 flex-1 rounded-lg border border-border">
        <ResizablePanel defaultSize="66%" minSize="30%">
          <ResizablePanelGroup orientation="horizontal">
            <ResizablePanel defaultSize="30%" minSize="20%">
              <div className="flex h-full min-h-0 flex-col">
                <div className="flex shrink-0 items-center border-b border-border px-2 py-1.5">
                  <Segmented size="sm" role="tablist" label={t("보기")} value={side} onChange={setSide} options={[{ value: "actions", label: t("액션"), count: model.actions.length }, { value: "metadata", label: t("메타데이터") }]} />
                </div>
                {side === "actions"
                  ? <ActionList actions={model.actions} selected={selected} window={stretch} onSelect={select} onShowAll={showAll} />
                  : <MetadataView model={model} duration={span} />}
              </div>
            </ResizablePanel>
            <ResizableHandle />
            <ResizablePanel minSize="30%">
              <SnapshotPane action={action} url={url} ratio={model.viewport ? model.viewport.width / model.viewport.height : undefined} tab={tab} onTab={setTab} recording={recording} picture={picture} />
            </ResizablePanel>
          </ResizablePanelGroup>
        </ResizablePanel>
        <ResizableHandle className="h-px w-full after:inset-x-0 after:inset-y-auto after:top-1/2 after:h-3 after:w-full after:-translate-y-1/2 after:translate-x-0 [&>div]:rotate-90" />
        <ResizablePanel minSize="15%">
          <DetailTabs model={model} action={action} window={stretch} onSelect={select} picture={picture} recordingUrl={recordingUrl} />
        </ResizablePanel>
      </ResizablePanelGroup>}
    </div>
  );
}
