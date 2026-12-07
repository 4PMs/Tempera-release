/** What the independent verification says about one CWE, as the findings endpoint returns it per finding. */
export type CweVerification = {
  runs: number;
  with_results: number;
  findings: number;
  verified?: number;
  inconclusive?: number;
  refuted?: number;
  not_verified?: number;
};

const PARTS: [keyof CweVerification, string][] = [
  ["verified", "독립 검증됨"], ["inconclusive", "증적 부족"], ["refuted", "반박됨"], ["not_verified", "검증 안 됨"],
];

export const VERIFICATION_NOTE = "Console의 검토 상태와 별개입니다. 증적 부족과 기록 없음은 취약점이 없다는 뜻이 아니고, 오탐이라는 뜻도 아닙니다.";

/** The words for a CWE's cell: the counts per verdict, or "no record" (not refuted, not a false positive, not a verdict). */
export function verificationText(v: CweVerification | null | undefined): { parts: { label: string; n: number }[]; runs: number; withResults: number } {
  const parts = v?.findings ? PARTS.filter(([key]) => v[key]).map(([key, label]) => ({ label, n: Number(v[key]) })) : [];
  return { parts, runs: v?.runs ?? 0, withResults: v?.with_results ?? 0 };
}

/** The column is drawn only when some CWE has a record; otherwise it would repeat "no record" on every row. */
export const hasVerification = (items: { verification?: CweVerification | null }[]) => items.some((item) => item.verification?.findings);

/**
 * The environment's trust in its own findings, from every CWE's independent-verification record: of the verdicts reached
 * (verified or refuted — inconclusive and not-verified are not verdicts), what share matched. Null without a single verdict.
 */
export function aggregateVerification(items: { verification?: CweVerification | null }[]): { matchRate: number | null; verified: number; refuted: number; inconclusive: number; notVerified: number } {
  let verified = 0, refuted = 0, inconclusive = 0, notVerified = 0;
  for (const item of items) {
    const v = item.verification;
    if (!v?.findings) continue;
    verified += v.verified ?? 0;
    refuted += v.refuted ?? 0;
    inconclusive += v.inconclusive ?? 0;
    notVerified += v.not_verified ?? 0;
  }
  const verdicts = verified + refuted;
  return { matchRate: verdicts > 0 ? Math.round((verified / verdicts) * 100) : null, verified, refuted, inconclusive, notVerified };
}
