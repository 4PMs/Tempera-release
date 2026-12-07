import { useEffect, useState } from "react";
import { Download } from "@/components/ui/icons";
import { t } from "@/i18n";
import { api, artifactDownloadUrl } from "../../api/client";
import { LiveMirror } from "../browser-mirror/LiveMirror";
import type { TraceModel } from "../browser-mirror/traceModel";
import { ReportPanel } from "./ReportPanel";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../ui/shadcn/tabs";
import { ClassificationPanel } from "./ClassificationPanel";
import type { RunDetailArtifact } from "../run-detail/types";
import { RunLog } from "./RunLog";
import { ShellTerminal } from "./ShellTerminal";
import type { LogLine, ShellCommand } from "./useRunMonitor";

const empty = (text: string) => <p className="m-0 px-4 py-10 text-center text-sm text-muted-foreground">{text}</p>;

function Artifacts({ runId }: { runId: string }) {
  const [items, setItems] = useState<RunDetailArtifact[]>([]);
  useEffect(() => {
    let stale = false;
    api.getArtifacts(runId).then((body: unknown) => { if (!stale) setItems(Array.isArray(body) ? body as RunDetailArtifact[] : []); }).catch(() => { if (!stale) setItems([]); });
    return () => { stale = true; };
  }, [runId]);
  if (items.length === 0) return empty(t("아티팩트가 없습니다"));
  return (
    <ul className="m-0 list-none divide-y divide-border">
      {items.map((item) => (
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
export function SidePanels({ runId, live, log, shell, trace }: { runId: string; live: boolean; log: LogLine[]; shell: ShellCommand[]; /** What the agent's browser did, read once by the page so the feed and this panel show the same pictures. */ trace: { model: TraceModel; loaded: boolean } }) {
  // A Run that drives a browser opens on the browser: that is the thing to watch. Anything chosen by hand stays chosen.
  const { model, loaded } = trace;
  const browser = model.actions.length > 0;
  const [chosen, setChosen] = useState<string>();
  const screen = <TabsTrigger className="flex-none px-1" value="screen">{t("브라우저")}</TabsTrigger>;
  return (
    <Tabs value={chosen ?? (browser ? "screen" : "report")} onValueChange={setChosen} className="flex min-h-0 flex-1 flex-col gap-0">
      <div className="shrink-0 overflow-x-auto px-4 pt-2">
        <TabsList variant="line" className="w-full justify-start gap-4 border-b border-border">
          {browser && screen}
          {shell.length > 0 && <TabsTrigger className="flex-none px-1" value="terminal">{t("터미널")}</TabsTrigger>}
          <TabsTrigger className="flex-none px-1" value="taxonomy">{t("분류")}</TabsTrigger>
          <TabsTrigger className="flex-none px-1" value="report">{t("보고서")}</TabsTrigger>
          {!browser && screen}
          <TabsTrigger className="flex-none px-1" value="artifacts">{t("아티팩트")}</TabsTrigger>
          <TabsTrigger className="flex-none px-1" value="log">{t("로그")}</TabsTrigger>
        </TabsList>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto pb-16">
        <TabsContent value="terminal" className="h-full"><ShellTerminal commands={shell} live={live} /></TabsContent>
        <TabsContent value="log"><RunLog lines={log} live={live} /></TabsContent>
        <TabsContent value="taxonomy"><ClassificationPanel runId={runId} live={live} /></TabsContent>
        <TabsContent value="report"><ReportPanel runId={runId} live={live} /></TabsContent>
        <TabsContent value="screen"><LiveMirror runId={runId} live={live} model={model} loaded={loaded} /></TabsContent>
        <TabsContent value="artifacts"><Artifacts runId={runId} /></TabsContent>
      </div>
    </Tabs>
  );
}
