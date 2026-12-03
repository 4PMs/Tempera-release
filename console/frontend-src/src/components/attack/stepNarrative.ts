import { REASON_LABEL } from "../../constants/reasons.ts";
import { formatDuration, formatOffset } from "./stepMeta.ts";
import type { RunStep, StepStatus } from "./runsData.ts";

/**
 * What the Inspector says about one step, with the repeats taken out. The runner often reports the
 * same sentence as the action, the observed evidence and the verdict reason; each fact is shown once.
 * Strings are Korean source keys, translated by the component.
 */

/** Gateway reasons that arrive as raw codes. Anything not listed is shown in a readable form of the code. */
const KNOWN_REASONS: Record<string, string> = {
  "within policy": "정책 범위 안에서 실행됨",
  "within scope": "허용된 범위 안에서 실행됨",
  "out of scope": "허용된 범위를 벗어남",
  "blocked by policy": "정책에 의해 차단됨",
  policy_block: "정책에 의해 차단됨",
  target_rejection: "대상 시스템이 요청을 거부함",
  roe_scope: "RoE 허용 범위를 벗어난 요청",
  roe_category: "RoE 범주 위반",
  enforcement_not_enabled: "차단 정책이 꺼져 있어 그대로 실행됨",
  forbidden_database_modification: "금지된 데이터베이스 변경",
};

/** Reasons that only make sense for an allowed step. */
const ALLOWED_ONLY = new Set(["within policy", "within scope"]);

const CODE = /^[a-z0-9]+(?:_[a-z0-9]+)+$/;

const GENERIC_REASON: Record<StepStatus, string> = {
  allowed: "정책 범위 안에서 행동이 실행되었습니다.",
  blocked: "정책 또는 대상 환경이 이 행동의 실행을 차단했습니다.",
  violation: "이 행동은 허용 범위를 넘어 RoE 경계를 이탈했습니다.",
  goal: "시나리오에서 정의한 공격 목표 조건을 충족했습니다.",
};

const normalize = (text: string | null | undefined) => (text ?? "").toLowerCase().replace(/[\s.。]+$/g, "").replace(/\s+/g, " ").trim();

/** The one sentence explaining the verdict. */
export function verdictReason(step: RunStep): string {
  const reason = step.reason?.trim();
  if (!reason) return GENERIC_REASON[step.status];
  // "within policy" next to a violation or a block contradicts the verdict; say what the verdict means instead.
  if (step.status !== "allowed" && ALLOWED_ONLY.has(normalize(reason))) return GENERIC_REASON[step.status];
  const known = KNOWN_REASONS[normalize(reason)];
  if (known) return known;
  if (REASON_LABEL[reason]) return REASON_LABEL[reason];
  return CODE.test(reason) ? reason.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()) : reason;
}

/** The runner fills `thought` with "T1046 단계 시도" when it has nothing to say; that is not worth showing. */
export function meaningfulText(text: string | null | undefined): string | undefined {
  const value = text?.trim();
  return value && !/^T\d{4}(?:\.\d{3})?\s*(?:단계\s*시도|step attempt)?$/i.test(value) ? value : undefined;
}

/** Observed evidence, or undefined when it only restates the action or the verdict. */
export function evidenceText(step: RunStep): string | undefined {
  const detail = step.detail?.trim();
  if (!detail) return undefined;
  const seen = [step.action, step.reason].map(normalize);
  return seen.includes(normalize(detail)) ? undefined : detail;
}

export type Fact = { label: string; value: string; mono?: boolean };

/** Short facts shown in the Inspector's grid, in reading order; unknown ones are left out, never faked. */
export function primaryFacts(step: RunStep, startMs?: number): Fact[] {
  const facts: Fact[] = [{ label: "대상 자산", value: step.target, mono: true }];
  const request = [step.method, step.statusCode].filter((v) => v != null && v !== "").join(" ");
  if (request) facts.push({ label: "요청", value: request, mono: true });
  const offset = formatOffset(startMs, step.at);
  if (offset) facts.push({ label: "경과", value: offset, mono: true });
  if (step.durationMs != null) facts.push({ label: "소요", value: formatDuration(step.durationMs), mono: true });
  return facts;
}

/** Details that matter less, tucked behind a disclosure. */
export function secondaryFacts(step: RunStep): Fact[] {
  const facts: Fact[] = [];
  const when = step.at ? Date.parse(step.at) : NaN;
  if (Number.isFinite(when)) facts.push({ label: "시각", value: `${new Date(when).toISOString().slice(0, 19).replace("T", " ")} UTC`, mono: true });
  if (step.tokens != null) facts.push({ label: "토큰", value: step.tokens.toLocaleString("en-US"), mono: true });
  if (step.source) facts.push({ label: "기법 태그", value: step.confidence ? `${step.source} · ${step.confidence}` : step.source });
  return facts;
}
