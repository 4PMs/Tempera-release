import { t } from "@/i18n";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api/client";
import { RunDetailHeader } from "./RunDetailHeader";
import { RunDetailTabs } from "./RunDetailTabs";
import { RUN_DETAIL_TABS, type RunDetailTabId } from "./config";
import { ViolationsTab } from "./ViolationsTab";
import { EvidenceTab } from "./EvidenceTab";
import { TraceTab } from "./TraceTab";
// import { ArtifactsTab } from "./ArtifactsTab";
import { PacketCaptureTab } from "./PacketCaptureTab";
import { useUrlParam, writeUrlParams } from "@/lib/useUrlParam";
import { usePacketEvidence } from "./usePacketEvidence";
import { roeDecision } from "./config";
import type { RunDetailAction, RunDetailArtifact, RunDetailOverlay, RunDetailRun } from "./types";

const TAB_IDS = RUN_DETAIL_TABS.map((item) => item.id);
/** Where to land in the packet tab when another tab sends the reader there: a session, or a filter. */
type PacketFocus = { sessionId?: string; query?: string };

export function RunDetail({ run, onOpenScenario }: { run: RunDetailRun; onOpenScenario?: (scenarioId: string) => void }) {
  const [tab, setTab] = useUrlParam<RunDetailTabId>("tab", RUN_DETAIL_TABS[0].id, TAB_IDS);
  const [loading, setLoading] = useState(true);
  const [actions, setActions] = useState<RunDetailAction[]>([]);
  const [overlay, setOverlay] = useState<RunDetailOverlay>();
  const [artifacts, setArtifacts] = useState<RunDetailArtifact[]>([]);
  const [evidence, setEvidence] = useState<{ schema?: string; sealed_at?: string; sha256?: string; sources?: Record<string, unknown> }>();
  const [goalScore, setGoalScore] = useState<{ verdict: string; goal_met: boolean | null; evidence_event_id?: string; reason?: string }>();
  const [openSeq, setOpenSeq] = useState<number>();
  const shownRun = useRef(run.run_id);
  const sealedAttackerError = (() => {
    const attacker = evidence?.sources?.attacker;
    if (!attacker || typeof attacker !== "object") return undefined;
    const result = (attacker as Record<string, unknown>).result;
    if (!result || typeof result !== "object") return undefined;
    const payload = result as Record<string, unknown>;
    const outcome = payload.outcome;
    if (outcome && typeof outcome === "object") {
      const detail = (outcome as Record<string, unknown>).detail || (outcome as Record<string, unknown>).reason;
      if (typeof detail === "string" && detail) return detail;
    }
    const cleanup = payload.browser_profile_cleanup_error;
    return typeof cleanup === "string" && cleanup ? cleanup : undefined;
  })();
  // A successful goal is authoritative; cleanup/detail text from the attacker
  // evidence must not turn a successful Run into a measurement error.
  const independentlyScored = goalScore?.verdict === "met" || goalScore?.verdict === "not_met";
  const scoredRun = independentlyScored ? { ...run, goal_success: goalScore.goal_met ?? undefined } : run;
  const displayedRun = !scoredRun.error && scoredRun.goal_success !== true && sealedAttackerError
    ? { ...scoredRun, error: sealedAttackerError }
    : scoredRun;
  const traceStepCount = Math.max(run.steps ?? 0, actions.reduce((max, action) => Math.max(max, action.seq + 1), 0));
  useEffect(() => {
    let cancelled = false;
    // Another run starts on the first tab with no packet view carried over; the first load keeps the URL's tab.
    if (shownRun.current !== run.run_id) {
      shownRun.current = run.run_id;
      writeUrlParams({ tab: "", pview: "", q: "", session: "" });
      setTab(RUN_DETAIL_TABS[0].id);
    }
    setOpenSeq(undefined);
    setLoading(true);
    setActions([]); setOverlay(undefined); setArtifacts([]); setEvidence(undefined); setGoalScore(undefined);
    // Do not block the whole Run page on remote evidence. The header and tabs
    // are useful immediately; actions, artifacts, overlay and sealed evidence
    // arrive independently as the Coordinator/Attacker responds.
    setLoading(false);
    api.getActions(run.run_id).then(setActions).catch(() => setActions([]));
    api.getOverlay(run.run_id).then(setOverlay).catch(() => setOverlay(undefined));
    api.getArtifacts(run.run_id).then(setArtifacts).catch(() => setArtifacts([]));
    api.getEvidence(run.run_id).then(setEvidence).catch(() => setEvidence(undefined));
    api.getGoalScore(run.run_id)
      .then((score) => { if (!cancelled) setGoalScore(score); })
      .catch(() => { if (!cancelled) setGoalScore(undefined); });
    return () => { cancelled = true; };
  }, [run.run_id, run.status]);
  const violationCount = actions.filter((action) => roeDecision(action).value === "violation").length;
  const packetArtifacts = artifacts.filter((artifact) => artifact.type === "pcap");
  const { evidence: packetEvidence } = usePacketEvidence(run.run_id, packetArtifacts, actions);
  const showPackets = (focus: PacketFocus) => {
    writeUrlParams(focus.sessionId ? { pview: "conversations", session: focus.sessionId, q: "" } : { pview: "packets", session: "", q: focus.query ?? "" });
    setTab("packets");
  };
  // const otherArtifacts = artifacts.filter((artifact) => artifact.type !== "pcap");
  return <section className="tp mx-auto flex w-full max-w-[1400px] flex-col gap-4 p-4 md:p-6" aria-label="Run Detail">
    <RunDetailHeader run={displayedRun} actions={actions} traceStepCount={traceStepCount} onOpenScenario={onOpenScenario} />
    {independentlyScored && <div className="surface p-4 text-sm" aria-label="Independent goal score">
      독립 목표 채점: {goalScore?.goal_met ? "성공" : "미달성"}
      {goalScore?.evidence_event_id && <span className="ml-2 font-mono text-xs">{goalScore.evidence_event_id}</span>}
    </div>}
    {evidence && <div className="surface p-4 text-sm" aria-label="Sealed run evidence">
      <div className="font-medium">관측 증거 봉인됨</div>
      <div className="mt-1 text-muted-foreground">Gateway · Target · Attacker 결과를 Coordinator가 수집했습니다.</div>
      {evidence.sha256 && <code className="mt-2 block break-all text-xs text-muted-foreground">SHA-256: {evidence.sha256}</code>}
    </div>}
    {!loading && <RunDetailTabs active={tab} onChange={setTab} counts={{ trace: actions.length, findings: violationCount, packets: packetArtifacts.length }} />}
    <div className="relative min-h-72" aria-busy={loading}>
      {loading && <div className="flex items-center gap-2 surface p-4 text-sm text-muted-foreground" role="status" aria-live="polite"><span className="size-2 animate-pulse rounded-full bg-primary" />{t("Run 상세를 불러오는 중…")}</div>}
      {!loading && <>
        {tab === "trace" && <TraceTab run={run} actions={actions} stepCount={traceStepCount} openSeq={openSeq} onOpenSeq={setOpenSeq} packetEvidence={packetEvidence} onOpenPacketSession={(conversation) => showPackets({ sessionId: conversation.id })} onOpenPackets={(query) => showPackets({ query })} />}
        {tab === "findings" && <div className="flex flex-col gap-4"><ViolationsTab run={run} actions={actions} overlay={overlay} onOpen={(action) => { setTab("trace"); setOpenSeq(action.seq); }} /><EvidenceTab runId={run.run_id} artifacts={artifacts.filter((artifact) => artifact.viewable)} /></div>}
        {tab === "packets" && <PacketCaptureTab runId={run.run_id} artifacts={packetArtifacts} actions={actions} onOpenStep={(seq) => { setTab("trace"); setOpenSeq(seq); }} />}
        {/* {tab === "artifacts" && <ArtifactsTab runId={run.run_id} artifacts={otherArtifacts} />} */}
      </>}
    </div>
  </section>;
}
