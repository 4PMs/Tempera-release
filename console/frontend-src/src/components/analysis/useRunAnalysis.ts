import { useEffect, useMemo, useState } from "react";
import { api, type RunFindingsResponse } from "../../api/client";
import type { RunDetailAction, RunDetailArtifact, RunDetailOverlay } from "../run-detail/types";
import type { EnvironmentRisk, VulnerabilityScore } from "../overview/findingsFeed";
import { buildRows, momentsOf, stagesOf, statsOf } from "./analysisModel";

/** What a Run spent: its budget, the totals and each model call (not each step: one call can lead to several actions). */
export type RunUsageDetail = {
  budget: number | null;
  completion_tokens: number | null;
  prompt_tokens: number | null;
  total_tokens: number | null;
  cache_read_tokens: number | null;
  cache_creation_tokens: number | null;
  calls: {
    index: number | null;
    prompt: number | null;
    completion: number | null;
    cache_read: number | null;
    cache_creation: number | null;
    latency_ms: number | null;
    model: string | null;
    provider: string | null;
    finish_reason: string | null;
  }[];
};

export type PocItem = { poc_id: number; kind: "artifact" | "note"; value: string; linked_at: string; linked_by: string };

/** What one Run proved about the target; the score is null where the Run did not reach the goal. */
export type RunWeakness = { id: string; name: string | null; owasp: { id: string; name: string } | null; cvss: string | null; cvss_source?: string; cvss_rationale?: string; state: string; step: number | null; score: VulnerabilityScore | null; url?: string; mitigation?: string[]; review?: { status?: "accepted" | "rejected"; note?: string | null; reviewed_at?: string; reviewed_by?: string }; poc_status?: "verified" | "missing" | "inapplicable"; poc_auto?: boolean; poc_manual_count?: number };
export type RunTechnique = { id: string; name: string | null; tactic_id: string | null; url?: string; state: string; steps: number[] };
export type RunWeaknesses = { techniques?: RunTechnique[]; state: string; mapped: boolean; score: EnvironmentRisk; weaknesses: RunWeakness[]; poc_summary?: { auto: boolean; confirmed_count: number; missing_poc_count: number; missing_poc_cwe_ids: string[] } };

export type RunGraphNode = { id: string; kind: string; [key: string]: unknown };
export type RunGraphEdge = { source: string; target: string; relation: string; [key: string]: unknown };
export type RunGraph = {
  knowledge_graph: { nodes: RunGraphNode[]; edges: RunGraphEdge[] };
  attack_chain: Record<string, unknown>[];
  assets: Record<string, unknown>[];
  facts: string[];
  findings: Record<string, unknown>[];
  intents: Record<string, unknown>[];
};

/** The settings the Run started with, from its config.json. */
export type RunConfig = Record<string, unknown>;

/**
 * Everything a finished Run has to analyse, loaded once: its actions (steps), the stages the agent worked in, what it spent, the files kept
 * for it and the settings it started with. The derived views (rows, stages, stats, moments) are computed here so every tab reads the same ones.
 */
export function useRunAnalysis(runId: string, enabled = true, details = true) {
  const [actions, setActions] = useState<RunDetailAction[]>([]);
  const [overlay, setOverlay] = useState<RunDetailOverlay>();
  const [artifacts, setArtifacts] = useState<RunDetailArtifact[]>([]);
  const [usage, setUsage] = useState<RunUsageDetail>();
  const [contract, setContract] = useState<Record<string, unknown>>();
  const [weaknesses, setWeaknesses] = useState<RunWeaknesses>();
  const [normalizedFindings, setNormalizedFindings] = useState<RunFindingsResponse>();
  const [graph, setGraph] = useState<RunGraph>();
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!enabled) return;
    let stale = false;
    setLoading(true);
    setActions([]); setOverlay(undefined); setArtifacts([]); setUsage(undefined); setContract(undefined); setWeaknesses(undefined); setNormalizedFindings(undefined); setGraph(undefined);
    const actionsReady = api.getActions(runId)
      .then((next: RunDetailAction[]) => { if (!stale) setActions(next); })
      .catch(() => undefined);
    void actionsReady.finally(() => { if (!stale) setLoading(false); });
    api.getArtifacts(runId)
      .then((next: RunDetailArtifact[]) => { if (!stale) setArtifacts(next); })
      .catch(() => undefined);
    api.getRunGraph(runId)
      .then((next: RunGraph) => { if (!stale) setGraph(next); })
      .catch(() => undefined);
    return () => { stale = true; };
  }, [runId, enabled]);

  useEffect(() => {
    if (!enabled || !details) return;
    let stale = false;
    api.getOverlay(runId)
      .then((next: RunDetailOverlay) => { if (!stale) setOverlay(next); })
      .catch(() => undefined);
    api.getUsage(runId)
      .then((next: RunUsageDetail) => { if (!stale) setUsage(next); })
      .catch(() => undefined);
    api.getRunContract(runId)
      .then((next: Record<string, unknown>) => { if (!stale) setContract(next); })
      .catch(() => undefined);
    api.getRunWeaknesses(runId)
      .then((next: RunWeaknesses) => { if (!stale) setWeaknesses(next); })
      .catch(() => undefined);
    api.getRunFindings(runId)
      .then((next) => { if (!stale) setNormalizedFindings(next); })
      .catch(() => undefined);
    return () => { stale = true; };
  }, [runId, enabled, details]);

  const rows = useMemo(() => buildRows(actions), [actions]);
  const stages = useMemo(() => stagesOf(rows, overlay), [rows, overlay]);
  const stats = useMemo(() => statsOf(rows), [rows]);
  const moments = useMemo(() => momentsOf(rows), [rows]);
  const config = useMemo<RunConfig | undefined>(() => {
    const content = artifacts.find((artifact) => artifact.name === "config.json")?.content;
    try { return content ? (JSON.parse(content) as RunConfig) : undefined; } catch { return undefined; }
  }, [artifacts]);

  return { actions, overlay, artifacts, usage, contract, weaknesses, normalizedFindings, graph, config, rows, stages, stats, moments, loading };
}
