export type MobileSeverity = "high" | "warning" | "info" | "secure";

export type MobileRow = { id: string; severity: MobileSeverity; title: string; detail: string; evidence_count?: number };
export type MobileCandidate = { id: string; title: string; status: string; rationale: string; recheck_available: boolean };
export type MobileReport = {
  status: string | null;
  app: { package_name: string | null; version_name: string | null; min_sdk: number | null; target_sdk: number | null; apk_sha256: string | null; device_ref: string | null };
  counts: Record<MobileSeverity, number>;
  manifest: MobileRow[];
  permissions: { name: string; severity: MobileSeverity }[];
  components: { name: string; kind: string }[];
  code: MobileRow[];
  runtime: { status: string | null; launched: boolean; foreground_observed: boolean } | null;
  captures: string[];
  review_candidates: MobileCandidate[];
  verification: { candidate_id: string | null; status: string | null; verdict: string | null; reason: string | null; missing_evidence: string[] } | null;
};

export const SEVERITIES: MobileSeverity[] = ["high", "warning", "info", "secure"];
export const SEVERITY_LABEL: Record<MobileSeverity, string> = { high: "높음", warning: "경고", info: "정보", secure: "안전" };
export const SEVERITY_TONE: Record<MobileSeverity, "danger" | "warning" | "info" | "success"> = { high: "danger", warning: "warning", info: "info", secure: "success" };

const RECHECKABLE = /^mobile-[a-z-]+-review$/;

/** The Run that rechecks one candidate on the same device and package: the Console-safe selection plus the candidate id, nothing else. */
export function recheckRequest(report: MobileReport, candidateId: string) {
  const { device_ref: deviceRef, package_name: packageName } = report.app;
  const candidate = report.review_candidates.find((item) => item.id === candidateId);
  if (!deviceRef || !packageName || !candidate?.recheck_available || !RECHECKABLE.test(candidateId)) {
    throw new Error("이 항목은 다시 확인할 수 없습니다.");
  }
  return { mobile: { device_ref: deviceRef, package_name: packageName, verification_candidate_id: candidateId } };
}

/** "abcdef0123…" for a long digest. */
export const shortDigest = (value: string | null | undefined) => (value ? `${value.slice(0, 12)}…` : "—");
