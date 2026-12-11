import { useEffect, useRef, useState } from "react";
import { Download } from "@/components/ui/icons";
import { t } from "@/i18n";
import { api, artifactDownloadUrl } from "../../api/client";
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
  const [chosen, setChosen] = useState<string>();
  const previousLive = useRef(live);
  useEffect(() => {
    if (previousLive.current && !live) setChosen("report");
    previousLive.current = live;
  }, [live]);
  useEffect(() => { setChosen(undefined); previousLive.current = live; }, [runId]);
  const waiting = live || idle;
  const defaultTab = live && watchBrowser ? "screen" : "report";
  return (
    <Tabs value={chosen ?? defaultTab} onValueChange={setChosen} className="flex min-h-0 flex-1 flex-col gap-0">
      {/* A tab's place never moves once it has one: whether a tab appears depends on the Run's state, but its position among
          the others never does, so a spot that was just clicked still holds the same tab next time. Hidden overflow fades out
          instead of cutting off sharply, so a tab scrolled out of view still reads as "more", not "gone". */}
      <div className="shrink-0 overflow-x-auto pt-2 [mask-image:linear-gradient(to_right,black_calc(100%-1.5rem),transparent)]">
        <TabsList variant="line" className="w-full justify-start gap-4 border-b border-border px-4">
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
        <TabsContent value="screen" className="h-full"><LiveMirror runId={runId} live={live} waiting={waiting} model={model} loaded={loaded} /></TabsContent>
        <TabsContent value="artifacts"><Artifacts runId={runId} idle={idle} waiting={waiting} /></TabsContent>
      </div>
    </Tabs>
  );
}
