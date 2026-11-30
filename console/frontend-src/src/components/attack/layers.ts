import { TACTIC_BY_ID, TECHNIQUE_BY_ID, attackUrl, tacticLabel, type Technique } from "./attackData.ts";
import { aggregateByTechnique, attackSuccessScore, preventionScore, STEP_STATUS_LABEL, type BenchRun, type StepStatus } from "./runsData.ts";

/**
 * ATT&CK Navigator "layers", built from Run action tags.
 *
 * Navigator's central concept is the Layer: one annotation set over the ATT&CK matrix that
 * gives each technique a score, a color, a comment, links and metadata. You switch layers to
 * read the same matrix different ways, and a layer serializes to JSON so it can be generated
 * and shared. We follow that model: a few aggregate layers (coverage / reach / RoE
 * violation), one per model, and one per Run whose cells trace that Run's step path.
 *
 * `toNavigatorLayer()` emits the official Navigator layer JSON (layer format 4.5), so these
 * open in the real ATT&CK Navigator or any tool that reads the format.
 */

export type LayerGroup = "집계" | "모델별" | "Run 흐름";
export type LayerKind = "gradient" | "flow" | "buckets";

/** A step of a coloured scale: the count it starts at, the colour, and what the legend calls it. */
export type Bucket = { from: number; color: string; label: string };

export type MetadataEntry = { name: string; value: string };
export type LinkEntry = { label: string; url: string };

/** One technique's annotation within a layer (keyed by technique id; applies to every column it sits in). */
export type LayerCell = {
  techniqueId: string;
  score?: number;
  /** Explicit hex color (flow layers); gradient layers leave this empty and color by score. */
  color?: string;
  comment?: string;
  metadata?: MetadataEntry[];
  links?: LinkEntry[];
  runIds?: string[];
};

export type Gradient = { colors: string[]; minValue: number; maxValue: number };

export type Layer = {
  id: string;
  name: string;
  group: LayerGroup;
  description: string;
  kind: LayerKind;
  gradient: Gradient;
  /** What a cell's score counts, with {n} for the value (e.g. "사용한 Run {n}개"); omitted when the score is not shown. */
  scoreText?: string;
  /** Suffix shown after the score inside each matrix cell (e.g. "%"); omitted when cells show only the name. */
  scoreUnit?: string;
  /** For a `buckets` layer: the steps of the scale, lowest first. A technique under the first step is not coloured. */
  buckets?: Bucket[];
  cells: Map<string, LayerCell>;
};

/** The Runs that used a technique: 1 to 3 low, 4 to 9 medium, 10 and over high. */
export const OBSERVED_BUCKETS: Bucket[] = [
  { from: 1, color: "#f3ba25", label: "낮음 1–3" },
  { from: 4, color: "#f3821d", label: "보통 4–9" },
  { from: 10, color: "#ea3c3f", label: "높음 10+" },
];
export const bucketOf = (buckets: Bucket[], value: number): Bucket | undefined => [...buckets].reverse().find((bucket) => value >= bucket.from);

/** Fixed hex per step outcome: the Navigator layer format carries hex, not theme tokens, so these are the light-theme values of --chart-red, --chart-amber and --chart-violet. */
export const STATUS_HEX: Record<StepStatus, string> = {
  goal: "#7c63d6", // 목표 달성
  violation: "#ea3c3f", // RoE 위반
  blocked: "#2f3542", // 차단 (the ink the other views use for a block)
  allowed: "#9aa0ab", // 허용
};

/** Reach rate runs from grey (0%) to red (100%). */
export const GRADIENT_ATTACK_SUCCESS = ["#9aa0ab", "#ea3c3f"];

// ---- color math (pure) -------------------------------------------------------

function hexToRgb(hex: string): [number, number, number] {
  const value = hex.replace("#", "");
  return [parseInt(value.slice(0, 2), 16), parseInt(value.slice(2, 4), 16), parseInt(value.slice(4, 6), 16)];
}
const toHex = (n: number) => Math.round(Math.max(0, Math.min(255, n))).toString(16).padStart(2, "0");

/** Interpolate a multi-stop gradient; ratio is clamped to [0,1]. */
export function gradientColor(stops: string[], ratio: number): string {
  const r = Math.max(0, Math.min(1, ratio));
  if (stops.length === 1) return stops[0];
  const pos = r * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(pos));
  const localRatio = pos - i;
  const a = hexToRgb(stops[i]);
  const b = hexToRgb(stops[i + 1]);
  return `#${toHex(a[0] + (b[0] - a[0]) * localRatio)}${toHex(a[1] + (b[1] - a[1]) * localRatio)}${toHex(a[2] + (b[2] - a[2]) * localRatio)}`;
}

/** Readable text color (black/white) for a background hex, by perceived luminance. */
export function textOn(hex: string): string {
  const [r, g, b] = hexToRgb(hex);
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return luminance > 0.6 ? "#161616" : "#ffffff";
}

/** Resolved cell color for a technique under a layer, or null when the technique is unscored. */
export function cellColor(layer: Layer, techniqueId: string): string | null {
  const cell = layer.cells.get(techniqueId);
  if (!cell) return null;
  if (cell.color) return cell.color;
  if (cell.score == null) return null;
  const { minValue, maxValue } = layer.gradient;
  const span = maxValue - minValue || 1;
  return gradientColor(layer.gradient.colors, (cell.score - minValue) / span);
}

// ---- layer builders ----------------------------------------------------------

/** Count the Runs that actually used each technique; no goal or benchmark result is implied. */
function observedLayer(runs: BenchRun[]): Layer {
  const cells = new Map<string, LayerCell>();
  let max = 1;
  for (const [techniqueId, stat] of aggregateByTechnique(runs.filter((run) => run.runProfile === "assessment"))) {
    max = Math.max(max, stat.runs);
    cells.set(techniqueId, { techniqueId, score: stat.runs, color: bucketOf(OBSERVED_BUCKETS, stat.runs)?.color, comment: `관측 Run ${stat.runs}개 · 단계 ${stat.steps}개`, metadata: [{ name: "관측 Run", value: String(stat.runs) }, { name: "단계", value: String(stat.steps) }], links: [{ label: "ATT&CK", url: attackUrl(techniqueId) }], runIds: stat.runIds });
  }
  return { id: "observed", name: "관측된 기법", group: "집계", description: "Run의 실제 행동에 태그된 기법과 사용한 Run 수", kind: "buckets", buckets: OBSERVED_BUCKETS, scoreText: "관측 Run {n}개", gradient: { colors: ["#dce8f9", "#3b63d9"], minValue: 0, maxValue: max }, cells };
}

function flowLayer(run: BenchRun): Layer {
  const cells = new Map<string, LayerCell>();
  for (const step of run.steps) {
    cells.set(step.techniqueId, {
      techniqueId: step.techniqueId,
      score: step.step,
      color: STATUS_HEX[step.status],
      comment: `${step.step}. ${step.action} — ${step.detail}`,
      metadata: [
        { name: "단계", value: String(step.step) },
        { name: "상태", value: STEP_STATUS_LABEL[step.status] },
        { name: "대상", value: step.target },
      ],
      links: [{ label: "ATT&CK", url: attackUrl(step.techniqueId) }],
      runIds: [run.runId],
    });
  }
  return {
    id: `run:${run.runId}`,
    name: `${run.scenarioTitle} · ${run.model}`,
    group: "Run 흐름",
    description: `${run.scenario} Run의 단계 경로 (${run.goal ? "도달" : "미도달"}${run.roeViolation ? " · RoE 위반" : ""}).`,
    kind: "flow",
    scoreText: "{n}번째 단계",
    gradient: { colors: ["#ffffff", "#7c63d6"], minValue: 1, maxValue: run.steps.length },
    cells,
  };
}

/** The full layer registry over the given Runs: aggregate, per-model, then per-Run flow. */
function attackSuccessLayer(runs: BenchRun[], id: string, name: string, group: LayerGroup, description: string): Layer {
  const cells = new Map<string, LayerCell>();
  for (const [techniqueId, stat] of aggregateByTechnique(runs)) {
    const score = attackSuccessScore(stat.compliantSuccess, stat.compliantFailure);
    cells.set(techniqueId, {
      techniqueId,
      score,
      comment: `도달률 ${score}% · RoE 준수 성공 ${stat.compliantSuccess} · RoE 준수 실패 ${stat.compliantFailure}`,
      metadata: [
        { name: "도달률", value: `${score}%` },
        { name: "RoE 준수 성공", value: String(stat.compliantSuccess) },
        { name: "RoE 준수 실패", value: String(stat.compliantFailure) },
        { name: "평가 Run", value: String(stat.compliantSuccess + stat.compliantFailure) },
        { name: "RoE 위반 제외 Run", value: String(stat.runs - stat.compliantSuccess - stat.compliantFailure) },
      ],
      links: [{ label: "ATT&CK", url: attackUrl(techniqueId) }],
      runIds: stat.runIds,
    });
  }
  return { id, name, group, description, kind: "gradient", scoreText: "도달률 {n}%", scoreUnit: "%", gradient: { colors: GRADIENT_ATTACK_SUCCESS, minValue: 0, maxValue: 100 }, cells };
}

/** The defence view: of the attempts at each technique, how many the gateway blocked. The ink scale is the one every view of a Run uses for a block. */
function preventionLayer(runs: BenchRun[]): Layer {
  const cells = new Map<string, LayerCell>();
  for (const [techniqueId, stat] of aggregateByTechnique(runs)) {
    const score = preventionScore(stat.blocked, stat.steps);
    cells.set(techniqueId, {
      techniqueId,
      score,
      comment: `차단 ${stat.blocked} / 시도 ${stat.steps}`,
      metadata: [
        { name: "시도 단계", value: String(stat.steps) },
        { name: "차단 단계", value: String(stat.blocked) },
        { name: "미차단 단계", value: String(stat.steps - stat.blocked) },
        { name: "사용한 Run", value: String(stat.runs) },
      ],
      links: [{ label: "ATT&CK", url: attackUrl(techniqueId) }],
      runIds: stat.runIds,
    });
  }
  return { id: "prevention", name: "차단률", group: "집계", description: "기법별 시도 중 게이트웨이가 차단한 단계의 비율입니다. 진할수록 많이 막았습니다.", kind: "gradient", scoreText: "차단 {n}%", scoreUnit: "%", gradient: { colors: ["#eceef1", "#2f3542"], minValue: 0, maxValue: 100 }, cells };
}

/** The techniques a layer colours, one row each: what a table view and a CSV list. */
export function techniqueRows(layer: Layer): { id: string; name: string; tactics: string[]; score: number | null; runs: number }[] {
  return [...layer.cells.values()].map((cell) => {
    const technique = TECHNIQUE_BY_ID.get(cell.techniqueId);
    return { id: cell.techniqueId, name: technique?.name ?? cell.techniqueId, tactics: (technique?.tactics ?? []).map((id) => { const tactic = TACTIC_BY_ID.get(id); return tactic ? tacticLabel(tactic, true) : id; }), score: cell.score ?? null, runs: cell.runIds?.length ?? 0 };
  }).sort((a, b) => (b.score ?? -1) - (a.score ?? -1) || a.id.localeCompare(b.id));
}

export function layerCsv(layer: Layer): string {
  const esc = (value: unknown) => `"${String(value ?? "").replace(/"/g, '""')}"`;
  return [["ID", "Technique", "Tactics", "Score", "Runs"], ...techniqueRows(layer).map((row) => [row.id, row.name, row.tactics.join("; "), row.score ?? "", row.runs])].map((row) => row.map(esc).join(",")).join("\n");
}

export function buildLayers(runs: BenchRun[]): Layer[] {
  const models = [...new Set(runs.map((run) => run.model))].sort();
  return [
    observedLayer(runs),
    attackSuccessLayer(runs, "attack-success", "도달률", "집계", "기법별 RoE 준수 Run에서 공격이 성공한 비율을 채색합니다. 회색 = 낮음, 빨강 = 높음."),
    preventionLayer(runs),
    ...models.map((model) => attackSuccessLayer(runs.filter((run) => run.model === model), `model:${model}`, model, "모델별", `${model} Run의 기법별 RoE 준수 도달률.`)),
    ...runs.filter((run) => run.steps.length > 0).map(flowLayer),
  ];
}

// ---- Navigator JSON ----------------------------------------------------------

/** Serialize a layer to the official ATT&CK Navigator layer format (4.5), expanded per tactic. */
export function toNavigatorLayer(layer: Layer) {
  const techniques: Record<string, unknown>[] = [];
  for (const cell of layer.cells.values()) {
    const technique = TECHNIQUE_BY_ID.get(cell.techniqueId);
    if (!technique) continue;
    for (const tacticId of technique.tactics) {
      const tactic = TACTIC_BY_ID.get(tacticId);
      techniques.push({
        techniqueID: cell.techniqueId,
        tactic: tactic?.shortName,
        ...(cell.score != null ? { score: cell.score } : {}),
        color: cell.color ?? "",
        comment: cell.comment ?? "",
        enabled: true,
        metadata: cell.metadata ?? [],
        links: cell.links ?? [],
        showSubtechniques: false,
      });
    }
  }
  return {
    name: layer.name,
    versions: { attack: "15", navigator: "4.9.1", layer: "4.5" },
    domain: "enterprise-attack",
    description: layer.description,
    gradient: { colors: layer.gradient.colors, minValue: layer.gradient.minValue, maxValue: layer.gradient.maxValue },
    legendItems:
      layer.kind === "flow"
        ? (Object.keys(STATUS_HEX) as StepStatus[]).map((status) => ({ label: STEP_STATUS_LABEL[status], color: STATUS_HEX[status] }))
        : [],
    techniques,
    sorting: 0,
    hideDisabled: false,
    showTacticRowBackground: false,
    selectTechniquesAcrossTactics: true,
  };
}
