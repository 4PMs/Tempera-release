import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Check, Copy, FileText, Globe, Star } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/shadcn/tabs";
import { Time } from "@/components/ui/time";
import { cn } from "@/lib/utils";
import { useUrlParam } from "@/lib/useUrlParam";
import type { PageRun } from "../run-history/types";
import { useRunBookmarks } from "../run-bookmarks";
import { EvidenceTab } from "../run-detail/EvidenceTab";
import { PacketCaptureTab } from "../run-detail/PacketCaptureTab";
import { AgentTreeTab } from "./AgentTreeTab";
import { AttackMapTab } from "./AttackMapTab";
import { InputTab } from "./InputTab";
import { ModelLogTab } from "./ModelLogTab";
import { OverviewTab } from "./OverviewTab";
import { StepsTab } from "./StepsTab";
import { duration } from "./analysisModel";
import { MetaPill } from "./analysisUi";
import { useRunAnalysis } from "./useRunAnalysis";

const TABS = ["overview", "map", "steps", "tree", "evidence", "input", "model"] as const;
type TabId = (typeof TABS)[number];

type Props = {
  run: PageRun & { error?: string | null };
  /** What the Run is about, as the scenario names it. */
  title: string;
  onBack: () => void;
  onOpenReport: () => void;
  onOpenBrowser: () => void;
};

/**
 * A finished Run as an analysis workspace. The top is what Temporal puts over a Workflow (the Run's name and ID, its facts as pills, the
 * actions on it); under it the lenses of Pentera's test page, each a different way into the same record: the Overview (what happened), the
 * Attack Map (the path the agent took, one card per step, with a details panel), the Steps (Langfuse's trace: a tree to move through and
 * the open step in full), the Evidence (packets, screenshots), the Input (what the Run was given) and the Model log (what the model replied). A step chosen in one is the step shown in the next.
 */
export function RunAnalysisPage({ run, title, onBack, onOpenReport, onOpenBrowser }: Props) {
  const [tab, setTab] = useUrlParam<TabId>("tab", "overview", TABS);
  const [selected, setSelected] = useState<number | undefined>();
  const [copied, setCopied] = useState(false);
  const { isBookmarked, toggle } = useRunBookmarks();
  const analysis = useRunAnalysis(run.run_id);
  const { rows, stages, stats, moments, usage, contract, weaknesses, config, actions, artifacts, loading } = analysis;

  useEffect(() => { setSelected(undefined); }, [run.run_id]);
  // The first step worth a look, or else the first step, so the Steps and the Map open on something.
  const firstSeq = useMemo(() => (moments[0] ?? { seq: rows[0]?.seq }).seq, [moments, rows]);
  const open = (seq: number, next: TabId = "steps") => { setSelected(seq); setTab(next); };
  const current = selected ?? firstSeq;
  const move = (delta: number) => {
    const at = rows.findIndex((row) => row.seq === current);
    const next = rows[Math.min(Math.max(at + delta, 0), rows.length - 1)];
    if (next) setSelected(next.seq);
  };

  const packetArtifacts = artifacts.filter((artifact) => artifact.type === "pcap");
  const browsed = actions.some((action) => action.event_kind === "browser");
  const bookmarked = isBookmarked(run.run_id);
  const copy = () => { void navigator.clipboard?.writeText(run.run_id); setCopied(true); window.setTimeout(() => setCopied(false), 1500); };

  return (
    <section className="flex min-h-0 flex-1 flex-col" aria-label={t("Run 분석")}>
      <header className="flex flex-col gap-3 border-b border-border px-4 pb-0 pt-3 md:px-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <Button type="button" variant="ghost" size="sm" className="-ml-2 mb-1 h-7 text-muted-foreground" onClick={onBack}><ArrowLeft />{t("Run 목록")}</Button>
            <h1 className="m-0 truncate text-xl font-semibold tracking-tight">{title}</h1>
            <p className="m-0 mt-1 flex items-center gap-1 font-mono text-xs text-muted-foreground">{run.run_id}<button type="button" aria-label={t("복사")} onClick={copy} className="inline-flex size-5 items-center justify-center rounded border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:text-foreground">{copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}</button></p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" variant="outline" size="icon" aria-pressed={bookmarked} aria-label={t(bookmarked ? "즐겨찾기 제거" : "즐겨찾기 추가")} onClick={() => toggle(run.run_id)}><Star className={cn(bookmarked && "fill-current text-warning")} /></Button>
            {browsed && <Button type="button" variant="outline" size="sm" onClick={onOpenBrowser}><Globe />{t("브라우저 재생")}</Button>}
            <Button type="button" variant="outline" size="sm" onClick={onOpenReport}><FileText />{t("보고서")}</Button>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <MetaPill label={t("모델")}>{run.model ?? "—"}</MetaPill>
          {run.scenario && run.scenario !== title && <MetaPill label={t("시나리오")}>{run.scenario}</MetaPill>}
          <MetaPill label={t("단계")}>{stats.steps}</MetaPill>
          {run.max_steps != null && <MetaPill label={t("최대 단계")}>{run.max_steps}</MetaPill>}
          <MetaPill label={t("소요")}>{duration(run.duration_sec != null ? run.duration_sec * 1000 : null)}</MetaPill>
          {usage?.total_tokens != null && <MetaPill label={t("토큰")}>{usage.prompt_tokens?.toLocaleString() ?? "—"} → {usage.completion_tokens?.toLocaleString() ?? "—"} (Σ {usage.total_tokens.toLocaleString()})</MetaPill>}
          {run.started_at && <MetaPill label={t("시작")}><Time value={run.started_at} /></MetaPill>}
        </div>

        <Tabs value={tab} onValueChange={(next) => setTab(next as TabId)} className="gap-0">
          <TabsList variant="line" className="-mx-2 h-10 w-fit">
            <TabsTrigger value="overview">{t("개요")}</TabsTrigger>
            <TabsTrigger value="map">{t("공격 맵")}</TabsTrigger>
            <TabsTrigger value="steps">{t("단계")}<span className="ml-1.5 rounded-full bg-muted-foreground/20 px-1.5 text-xs tabular-nums">{rows.length}</span></TabsTrigger>
            <TabsTrigger value="tree">{t("실행 트리")}</TabsTrigger>
            <TabsTrigger value="evidence">{t("증거")}{packetArtifacts.length > 0 && <span className="ml-1.5 rounded-full bg-muted-foreground/20 px-1.5 text-xs tabular-nums">{packetArtifacts.length}</span>}</TabsTrigger>
            <TabsTrigger value="input">{t("입력")}</TabsTrigger>
            <TabsTrigger value="model">{t("모델 로그")}</TabsTrigger>
          </TabsList>
        </Tabs>
      </header>

      {loading ? (
        <div className="grid gap-3 p-6"><Skeleton className="h-28 w-full" /><Skeleton className="h-40 w-full" /></div>
      ) : (
        <Tabs value={tab} className="min-h-0 flex-1 gap-0">
          <TabsContent value="overview" className="min-h-0 flex-1 overflow-y-auto"><OverviewTab run={run} rows={rows} stages={stages} stats={stats} moments={moments} usage={usage} weaknesses={weaknesses} config={config} onOpenStep={(seq) => open(seq)} /></TabsContent>
          <TabsContent value="map" className="flex min-h-0 flex-1 flex-col"><AttackMapTab rows={rows} stages={stages} selected={current} onSelect={setSelected} onStep={move} /></TabsContent>
          <TabsContent value="steps" className="flex min-h-0 flex-1 flex-col"><StepsTab rows={rows} stages={stages} selected={current} onSelect={setSelected} /></TabsContent>
          <TabsContent value="tree" className="flex min-h-0 flex-1 flex-col"><AgentTreeTab stages={stages} onOpenStep={(seq) => open(seq)} /></TabsContent>
          <TabsContent value="evidence" className="min-h-0 flex-1 overflow-y-auto"><div className="flex flex-col gap-4 p-4 md:p-6"><PacketCaptureTab runId={run.run_id} artifacts={packetArtifacts} actions={actions} onOpenStep={(seq) => open(seq)} /><EvidenceTab runId={run.run_id} artifacts={artifacts.filter((artifact) => artifact.viewable)} /></div></TabsContent>
          <TabsContent value="input" className="min-h-0 flex-1 overflow-y-auto"><InputTab runId={run.run_id} config={config} contract={contract} artifacts={artifacts} /></TabsContent>
          <TabsContent value="model" className="min-h-0 flex-1 overflow-y-auto"><ModelLogTab runId={run.run_id} onOpenStep={(seq) => open(seq)} /></TabsContent>
        </Tabs>
      )}
    </section>
  );
}
