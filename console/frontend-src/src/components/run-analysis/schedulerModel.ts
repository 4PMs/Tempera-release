import { msg } from "../../i18n/index.ts";

/** Words for what the scheduler stored about a Run's Intents, objectives, workers and verification. A value not in a table keeps its own text. */
export const STATE: Record<string, string> = { open: msg("대기"), running: msg("실행 중"), done: msg("완료"), blocked: msg("완료 거부/차단"), stopped: msg("중지"), exhausted: msg("시간 소진"), handed_off: msg("이관") };
export const OBJECTIVE: Record<string, string> = { open: msg("미착수"), partially_covered: msg("일부 확보"), covered: msg("Coverage 확보"), met: msg("목표 달성"), abandoned: msg("포기") };
export const TRUST: Record<string, string> = { none: msg("없음"), self_reported: msg("Agent 주장"), observed: msg("관측"), independent: msg("독립 증적"), sealed: msg("봉인된 증적") };
export const VERDICT: Record<string, string> = { verified: msg("검증됨"), refuted: msg("반박됨"), contradicted: msg("모순"), insufficient: msg("증적 부족"), inconclusive: msg("판정 불가"), pass: msg("통과"), fail: msg("미충족") };
export const MODEL_NOTE: Record<string, string> = { "constraint self-check only": msg("실행 전 제약 확인에만 사용"), "only for free-text conditions, when enabled": msg("자유 서술 조건에만, 켜져 있을 때") };

/** "2026-12-01T00:00:00+00:00" as "2026-12-01 00:00:00Z"; a dash without a time. */
export const clock = (value: unknown) => (value ? String(value).replace("T", " ").replace(/\+00:00$/, "Z") : "—");

/** One agent's model use: none, or how many calls (and what for). `model` is false, true or a note. */
export function modelUse(agent: { model?: boolean | string; calls?: number }, say: (text: string) => string): string {
  if (agent.model === false) return say("없음(결정론적)");
  const note = typeof agent.model === "string" ? say(MODEL_NOTE[agent.model] ?? agent.model) : "";
  return `${note ? `${note} · ` : ""}${say("{n}회").replace("{n}", String(agent.calls ?? 0))}`;
}

/** What the progress log says happened, one sentence per event. */
export function progressEvents(events: { event: string; ever_progressed?: boolean }[] | undefined, say: (text: string) => string): string[] {
  return (events ?? []).map((item) => item.event === "replan_requested" ? say("새 관측·Coverage·증적 없음 → 제한적 재계획 요청")
    : item.event === "stalled" ? say("재계획 후에도 진전 없음 → 종료") + (item.ever_progressed ? say("(부분 완료)") : "") : item.event);
}
