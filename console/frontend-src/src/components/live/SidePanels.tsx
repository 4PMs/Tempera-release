import { useEffect, useRef, useState } from "react";
import { Download } from "@/components/ui/icons";
import { t } from "@/i18n";
import { api, artifactDownloadUrl, API_BASE_URL } from "../../api/client";
import { LiveMirror } from "../browser-mirror/LiveMirror";
import type { TraceModel } from "../browser-mirror/traceModel";
import { ReportPanel } from "./ReportPanel";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../ui/shadcn/tabs";
import { ClassificationPanel } from "./ClassificationPanel";
import type { RunDetailArtifact } from "../run-detail/types";
import { PanelEmpty } from "./PanelEmpty";
import { RunLog } from "./RunLog";
import { ShellTerminal } from "./ShellTerminal";
import { WorkerPanel } from "./WorkerPanel";
import type { LogLine, ShellCommand } from "./useRunMonitor";

// Files the Run writes about itself before it has done anything. They are not the Run's output, so a Run that has not started shows none.
const RUN_RECORD = /^agent\/(status|agent-config|config|aitl|agents)\.json$|^agent\/roe-filter\.md$/;

type MobileCapture = { capture_id: string; phase?: string; timestamp?: string };

function EmulatorScreen({ runId, capture, live }: { runId: string; capture: MobileCapture; live: boolean }) {
  const [shown, setShown] = useState("");
  const next = `${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/mobile-media/${encodeURIComponent(capture.capture_id)}.png?t=${encodeURIComponent(capture.timestamp ?? capture.capture_id)}`;
  useEffect(() => {
    let stale = false;
    const image = new Image();
    image.onload = () => { if (!stale) setShown(next); };
    image.src = next;
    return () => { stale = true; };
  }, [next]);
  const label = capture.phase === "live_preview" ? t("실시간 스냅샷 · 최신 프레임") : t("승인된 앱 실행 화면");
  return (
    <div className="flex min-h-full flex-col gap-3 p-3">
      <div className="overflow-hidden rounded-lg border border-border bg-background">
        <div className="flex h-[34px] items-center gap-2 border-b border-border bg-secondary px-3">
          <span className="min-w-0 flex-1 truncate rounded bg-background px-2 py-0.5 text-xs text-muted-foreground">{label}</span>
          {live && <span className="text-xs font-medium text-success">{t("갱신 중")}</span>}
        </div>
        {shown ? <img src={shown} alt={t("승인된 에뮬레이터 실행 화면")} className="block max-h-[52dvh] w-full bg-black object-contain" /> : <div className="grid aspect-video place-items-center bg-black px-4 text-center text-sm text-muted-foreground">{t("에뮬레이터 화면을 불러오는 중입니다")}</div>}
      </div>
      <p className="m-0 text-xs text-muted-foreground">{t("승인된 에뮬레이터의 화면 스냅샷만 표시합니다. 실제 휴대폰 화면과 ADB 식별자는 수집·표시하지 않습니다.")}</p>
    </div>
  );
}

function Artifacts({ runId, idle, waiting }: { runId: string; idle: boolean; waiting: boolean }) {
  const [items, setItems] = useState<RunDetailArtifact[]>([]);
  useEffect(() => {
    let stale = false;
    api.getArtifacts(runId).then((body: unknown) => { if (!stale) setItems(Array.isArray(body) ? body as RunDetailArtifact[] : []); }).catch(() => { if (!stale) setItems([]); });
    return () => { stale = true; };
  }, [runId]);
  const shown = idle ? items.filter((item) => !RUN_RECORD.test(item.name)) : items;
  if (shown.length === 0) return <PanelEmpty>{waiting ? t("아직 아티팩트가 없습니다") : t("아티팩트가 없습니다")}</PanelEmpty>;
  return (
    <ul className="m-0 list-none divide-y divide-border p-0">
      {shown.map((item) => (
        <li key={item.name} className="flex items-center gap-3 px-4 py-2.5 text-sm">
          <span className="min-w-0 flex-1 truncate" title={item.name}>{item.name}</span>
          <span className="text-xs tabular-nums text-muted-foreground">{Math.max(1, Math.round(item.bytes / 1024))} KB</span>
          {item.downloadable && <a href={artifactDownloadUrl(runId, item.name)} aria-label={`${t("다운로드")} ${item.name}`} className="grid size-7 place-items-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"><Download className="size-4" /></a>}
        </li>
      ))}
    </ul>
  );
}

/**
 * Beside the feed: the browser, the terminal, the classification, the report, the files and the raw log of the Run — the
 * evidence the step feed itself doesn't carry. The feed is the one place for "what happened, in order"; this panel never
 * repeats it in another shape.
 */
export function SidePanels({ runId, live, idle = false, log, shell, trace }: { runId: string; live: boolean; idle?: boolean; log: LogLine[]; shell: ShellCommand[]; /** What the agent's browser did, read once by the page so the feed and this panel show the same pictures. */ trace: { model: TraceModel; loaded: boolean } }) {
  // A live Run opens on the browser mirror: that is the thing to watch. Anything chosen by hand stays chosen.
  const { model, loaded } = trace;
  const browser = model.actions.length > 0;
  const watchBrowser = live || browser;
  const [mobileCapture, setMobileCapture] = useState<MobileCapture>();
  useEffect(() => {
    let stale = false;
    // The completed mobile report retains the final frame reference. Read it
    // first so an already-finished Run still opens with its emulator evidence
    // after a Console restart; live agent events then replace it as frames arrive.
    void api.getMobileReport(runId).then((report) => {
      const captureId = Array.isArray(report.captures) ? report.captures.at(-1) : undefined;
      if (!stale && typeof captureId === "string") setMobileCapture({ capture_id: captureId, phase: "live_preview" });
    }).catch(() => undefined);
    const read = () => {
      void api.getAgentEvents(runId).then((body: unknown) => {
        if (stale || !Array.isArray(body)) return;
        const captures = body.filter((event): event is MobileCapture & { event: string; status: string } =>
          Boolean(event && typeof event === "object" && (event as { event?: unknown }).event === "mobile_screen_capture" && (event as { status?: unknown }).status === "captured" && typeof (event as { capture_id?: unknown }).capture_id === "string"),
        );
        if (captures.length) setMobileCapture(captures.at(-1));
      }).catch(() => undefined);
    };
    read();
    if (!live) return () => { stale = true; };
    const timer = window.setInterval(read, 1000);
    return () => { stale = true; window.clearInterval(timer); };
  }, [live, runId]);
  const [chosen, setChosen] = useState<string>();
  const previousLive = useRef(live);
  useEffect(() => {
    if (previousLive.current && !live) setChosen("report");
    previousLive.current = live;
  }, [live]);
  useEffect(() => { setChosen(undefined); previousLive.current = live; }, [runId]);
  const waiting = live || idle;
  const defaultTab = mobileCapture ? "mobile" : live && watchBrowser ? "screen" : "report";
  return (
    <Tabs value={chosen ?? defaultTab} onValueChange={setChosen} className="flex min-h-0 flex-1 flex-col gap-0">
      {/* A tab's place never moves once it has one: whether a tab appears depends on the Run's state, but its position among
          the others never does, so a spot that was just clicked still holds the same tab next time. Hidden overflow fades out
          instead of cutting off sharply, so a tab scrolled out of view still reads as "more", not "gone". */}
      <div className="shrink-0 overflow-x-auto pt-2 [mask-image:linear-gradient(to_right,black_calc(100%-1.5rem),transparent)]">
        <TabsList variant="line" className="w-full justify-start gap-4 border-b border-border px-4">
          {mobileCapture && <TabsTrigger className="flex-none px-0" value="mobile">{t("에뮬레이터")}</TabsTrigger>}
          {watchBrowser && <TabsTrigger className="flex-none px-0" value="screen">{t("브라우저")}</TabsTrigger>}
          {shell.length > 0 && <TabsTrigger className="flex-none px-0" value="terminal">{t("터미널")}</TabsTrigger>}
          <TabsTrigger className="flex-none px-0" value="worker">{t("Worker")}</TabsTrigger>
          <TabsTrigger className="flex-none px-0" value="taxonomy">{t("분류")}</TabsTrigger>
          <TabsTrigger className="flex-none px-0" value="report">{t("보고서")}</TabsTrigger>
          <TabsTrigger className="flex-none px-0" value="artifacts">{t("아티팩트")}</TabsTrigger>
          <TabsTrigger className="flex-none px-0" value="log">{t("로그")}</TabsTrigger>
        </TabsList>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto pb-16">
        <TabsContent value="terminal" className="h-full"><ShellTerminal commands={shell} live={live} /></TabsContent>
        <TabsContent value="worker"><WorkerPanel runId={runId} live={live} waiting={waiting} /></TabsContent>
        <TabsContent value="log"><RunLog lines={log} live={live} waiting={waiting} /></TabsContent>
        <TabsContent value="taxonomy"><ClassificationPanel runId={runId} live={live} waiting={waiting} /></TabsContent>
        <TabsContent value="report"><ReportPanel runId={runId} live={live} idle={idle} /></TabsContent>
        <TabsContent value="mobile" className="h-full">{mobileCapture && <EmulatorScreen runId={runId} capture={mobileCapture} live={live} />}</TabsContent>
        <TabsContent value="screen" className="h-full"><LiveMirror runId={runId} live={live} waiting={waiting} model={model} loaded={loaded} /></TabsContent>
        <TabsContent value="artifacts"><Artifacts runId={runId} idle={idle} waiting={waiting} /></TabsContent>
      </div>
    </Tabs>
  );
}
