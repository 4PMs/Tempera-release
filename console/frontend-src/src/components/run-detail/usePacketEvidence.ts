import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { buildStepEvidence, type StepEvidence } from "./agentEvidence";
import { pickCapture, spanOf, type CaptureSpan } from "./captureChoice";
import { buildTimeline } from "./packetExplorer";
import { buildConversations } from "./packetInvestigation";
import { toEpoch } from "./sessionModel";
import type { PacketCaptureAnalysis, RunDetailAction, RunDetailArtifact } from "./types";

const cache = new Map<string, Promise<PacketCaptureAnalysis>>();

/** One request per capture, shared by the Packet Capture tab and the Trace step details. */
export function loadPacketAnalysis(runId: string, name: string): Promise<PacketCaptureAnalysis> {
  const key = `${runId}/${name}`;
  let request = cache.get(key);
  if (!request) {
    request = api.getPacketCapture(runId, name).catch((error: Error) => { cache.delete(key); throw error; });
    cache.set(key, request);
  }
  return request;
}

/**
 * The capture the agent's steps belong to. A run can hold several captures (an old one, a re-recorded
 * one); the one whose time span covers the most steps wins, otherwise the first. `ready` stays false
 * while the captures are being read to compare them; a single capture needs no comparison.
 */
export function useCaptureChoice(runId: string, artifacts: RunDetailArtifact[], actions: RunDetailAction[]): { name?: string; ready: boolean } {
  const names = artifacts.filter((artifact) => artifact.type === "pcap").map((artifact) => artifact.name).join("\n");
  const key = `${runId}|${names}`;
  const [spans, setSpans] = useState<{ key: string; list: CaptureSpan[] }>();

  useEffect(() => {
    const list = names ? names.split("\n") : [];
    if (list.length < 2) return;
    let cancelled = false;
    Promise.all(list.map((name) => loadPacketAnalysis(runId, name).then((analysis) => spanOf(name, analysis.packets)).catch((): CaptureSpan => ({ name }))))
      .then((result) => { if (!cancelled) setSpans({ key, list: result }); });
    return () => { cancelled = true; };
  }, [runId, names, key]);

  const list = names ? names.split("\n") : [];
  if (list.length < 2) return { name: list[0], ready: true };
  if (spans?.key !== key) return { ready: false };
  const times = actions.map((action) => toEpoch(action.timestamp)).filter((at): at is number => at != null);
  return { name: pickCapture(spans.list, times) ?? list[0], ready: true };
}

/** Packet evidence per agent step (by seq) for the run's capture; undefined while it loads or when there is none. */
export function usePacketEvidence(runId: string, artifacts: RunDetailArtifact[], actions: RunDetailAction[]) {
  const name = useCaptureChoice(runId, artifacts, actions).name;
  const [loaded, setLoaded] = useState<{ key: string; analysis: PacketCaptureAnalysis }>();
  const key = name ? `${runId}/${name}` : undefined;

  useEffect(() => {
    if (!name || !key) return;
    let cancelled = false;
    loadPacketAnalysis(runId, name).then((analysis) => { if (!cancelled) setLoaded({ key, analysis }); }).catch(() => undefined);
    return () => { cancelled = true; };
  }, [runId, name, key]);

  const analysis = loaded?.key === key ? loaded?.analysis : undefined;
  return useMemo(() => {
    if (!analysis || actions.length === 0) return { evidence: undefined as Map<number, StepEvidence> | undefined, origin: 0 };
    const conversations = buildConversations(analysis.packets);
    return {
      evidence: new Map(buildStepEvidence(actions, conversations).map((item) => [item.step.seq, item])),
      origin: buildTimeline(analysis.packets, 1)?.origin ?? 0,
    };
  }, [analysis, actions]);
}
