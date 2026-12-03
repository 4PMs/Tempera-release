import type { StepRow } from "../analysis/analysisModel.ts";
import { targetOf } from "./flowModel.ts";

type ExportRun = { run_id: string; scenario?: string; model?: string; provider?: string; status: string; goal_success?: boolean; goal_step?: number | null; started_at?: string | null; duration_sec?: number | null; steps?: number; termination_reason?: string };
type ExportWeakness = { id: string; name: string | null; state: string; step: number | null; cvss?: string | null; url?: string; owasp?: { id: string } | null; score: { value: number; band: string; vector: string; reproducibility: number } | null };

/** What the Run proved, one entry per weakness it proved: the part of the Run that other tools take in. */
const provenOf = (weaknesses: ExportWeakness[]) => weaknesses.filter((item) => item.state === "confirmed");

/** The Run as one JSON document: its result, what it proved and every step that acted. */
export function jsonOf(run: ExportRun, title: string, rows: StepRow[], weaknesses: ExportWeakness[]) {
  return {
    run: { id: run.run_id, scenario: run.scenario ?? null, title, model: run.model ?? null, provider: run.provider ?? null, status: run.status, started_at: run.started_at ?? null, duration_sec: run.duration_sec ?? null, termination_reason: run.termination_reason ?? null },
    result: { goal_reached: run.goal_success ?? null, goal_step: run.goal_step ?? null },
    findings: provenOf(weaknesses).map((item) => ({ cwe: item.id, name: item.name, owasp: item.owasp?.id ?? null, cvss: item.score?.value ?? null, severity: item.score?.band ?? null, vector: item.score?.vector ?? item.cvss ?? null, reproducibility: item.score?.reproducibility ?? null, step: item.step })),
    steps: rows.filter((row) => row.kind !== "done").map((row) => ({ step: row.seq, kind: row.kind, method: row.method ?? null, path: row.path ?? null, target: targetOf(row), status: row.status ?? null, verdict: row.verdict, thought: row.thought ?? null, took_ms: row.tookMs })),
  };
}

const LEVEL: Record<string, "error" | "warning" | "note"> = { critical: "error", high: "error", medium: "warning", low: "note" };

/** The weaknesses the Run proved as SARIF 2.1.0 (the format Nettacker also writes), for tools that read code-scanning results. */
export function sarifOf(run: ExportRun, rows: StepRow[], weaknesses: ExportWeakness[]) {
  const proven = provenOf(weaknesses);
  return {
    $schema: "https://json.schemastore.org/sarif-2.1.0.json",
    version: "2.1.0",
    runs: [{
      tool: { driver: { name: "Tempera", rules: proven.map((item) => ({ id: item.id, name: item.name ?? item.id, helpUri: item.url, properties: { cvss: item.score?.value ?? null, vector: item.score?.vector ?? null } })) } },
      results: proven.map((item) => {
        const row = rows.find((candidate) => candidate.seq === item.step);
        return {
          ruleId: item.id,
          level: LEVEL[item.score?.band ?? ""] ?? "note",
          message: { text: `${item.id} ${item.name ?? ""}`.trim() },
          locations: row ? [{ physicalLocation: { artifactLocation: { uri: targetOf(row) ?? "/" } } }] : [],
          properties: { run_id: run.run_id, step: item.step, cvss: item.score?.value ?? null },
        };
      }),
    }],
  };
}

const cell = (value: unknown) => { const text = value == null ? "" : String(value); return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text; };

/** Every step that acted, one line each. */
export function csvOf(rows: StepRow[]): string {
  const header = ["step", "kind", "method", "path", "status", "verdict", "thought", "took_ms"];
  const lines = rows.filter((row) => row.kind !== "done").map((row) => [row.seq, row.kind, row.method, row.path, row.status, row.verdict, row.thought, row.tookMs].map(cell).join(","));
  return [header.join(","), ...lines].join("\n");
}
