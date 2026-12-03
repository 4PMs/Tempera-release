import type { CorrelationResult, CorrelationSummary, CorrelationVerdict } from "./types";

export type VerdictTone = "success" | "warning" | "info" | "pending" | "danger";

/** How far a gateway request could be corroborated by independent observations. Ordered strongest first. */
export const VERDICT_ORDER: CorrelationVerdict[] = ["CONFIRMED", "BROWSER_OBSERVED", "DIRECT_REQUEST", "BROWSER_UNVERIFIED", "INCOMPLETE_EVIDENCE", "NO_IMPACT"];

export const VERDICT_META: Record<CorrelationVerdict, { label: string; help: string; tone: VerdictTone }> = {
  CONFIRMED: { label: "확인됨", tone: "success", help: "게이트웨이 요청이 독립된 관측(브라우저·시스템·DB)과 일치해 검증되었습니다." },
  BROWSER_OBSERVED: { label: "브라우저 관측됨", tone: "info", help: "브라우저 실행 근거는 확인됐지만 Tetragon 네트워크 증거는 매칭되지 않았습니다." },
  DIRECT_REQUEST: { label: "직접 요청만", tone: "info", help: "브라우저를 거치지 않은 직접 요청으로만 확인되었습니다." },
  BROWSER_UNVERIFIED: { label: "브라우저 미검증", tone: "warning", help: "요청은 확인되었지만 브라우저에서 실행된 것으로는 검증되지 않았습니다." },
  INCOMPLETE_EVIDENCE: { label: "증거 불충분", tone: "danger", help: "판정에 필요한 관측 증거가 부족해 결과를 신뢰하기 어렵습니다." },
  NO_IMPACT: { label: "영향 없음", tone: "pending", help: "관측된 영향이 없습니다." },
};

/** Correlation result per event, keyed by gateway seq (same 0-based numbering as the event's seq). */
export function verdictBySeq(correlation?: CorrelationSummary): Map<number, CorrelationResult> {
  return new Map((correlation?.results ?? []).map((result) => [result.matched_gateway_seq, result]));
}

/** Non-zero verdict counts, strongest first. */
export function summarizeVerdicts(correlation?: CorrelationSummary): { verdict: CorrelationVerdict; count: number }[] {
  return VERDICT_ORDER.map((verdict) => ({ verdict, count: correlation?.verdicts?.[verdict] ?? 0 })).filter((item) => item.count > 0);
}
