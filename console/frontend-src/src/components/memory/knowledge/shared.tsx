import type { MemoryDocument, MemoryFinding } from "@/api/client";
import { Badge, type Tone } from "@/components/ui/badge";
import { cweTitle, owaspTitle, techniqueTitle } from "@/constants/securityNames";
import { t } from "@/i18n";

export const SEVERITIES = ["critical", "high", "medium", "low", "info"] as const;
export type Severity = (typeof SEVERITIES)[number];
const SEVERITY_LABEL: Record<Severity, string> = { critical: "치명적", high: "높음", medium: "중간", low: "낮음", info: "정보" };
const SEVERITY_BADGE: Record<Severity, { tone?: Tone; className?: string }> = {
  critical: { tone: "danger" },
  high: { className: "bg-warning-solid/10 text-warning ring-warning-solid/30" },
  medium: { tone: "warning" },
  low: { tone: "neutral" },
  info: { tone: "neutral" },
};

export const severityOf = (value?: string): Severity => {
  const key = (value ?? "info").toLowerCase();
  return (SEVERITIES as readonly string[]).includes(key) ? (key as Severity) : "info";
};
export const severityRank = (value?: string) => SEVERITIES.indexOf(severityOf(value));

export function SeverityBadge({ severity }: { severity?: string }) {
  const key = severityOf(severity);
  const { tone, className } = SEVERITY_BADGE[key];
  return <Badge tone={tone} className={className}>{t(SEVERITY_LABEL[key])}</Badge>;
}

/** Whether the agent confirmed what it recorded against the target or only concluded it. Rows the agent did not write carry neither. */
export function VerificationBadge({ chunk }: { chunk: MemoryFinding }) {
  if (!chunk.verification) return null;
  return chunk.verification === "verified" ? <Badge tone="success">{t("확인됨")}</Badge> : <Badge tone="neutral">{t("추정")}</Badge>;
}

export const PARSE_LABEL: Record<MemoryDocument["parse_status"], string> = { waiting: "대기", running: "처리 중", succeeded: "완료", failed: "실패", skipped: "건너뜀" };

export const isEnabled = (chunk: MemoryFinding) => Boolean(chunk.enabled ?? true);

export function cweOf(chunk: MemoryFinding): string | null {
  if (chunk.cwe_id) return chunk.cwe_id;
  const match = (chunk.body ?? "").match(/CWE[:\s-]+(CWE-\d+)/i);
  return match ? match[1] : null;
}

/** The body without the header the indexer prepends ("Title | CWE: … | Technique: … | Severity: … | text"), which the card shows as fields. */
export function bodyOf(chunk: MemoryFinding): string {
  const raw = chunk.body ?? "";
  const kept = raw.split(/\s\|\s/).filter((part) => !/^(title|cwe|owasp|severity|technique|environment|scenario|evidence)\s*:/i.test(part.trim()) && part.trim() !== chunk.title.trim());
  const text = kept.join(" | ").trim();
  // a chunk that is only its header and its evidence has no prose of its own: the evidence is shown on its own
  return text.length > 0 ? text : raw.includes("Evidence:") ? "" : raw;
}

/** How a weakness was confirmed, as the indexer wrote it into the chunk: the request, the route to it, the techniques and the Run's accepted conclusion. */
export type Evidence = { recorded: boolean; request?: string; route: string[]; techniques: string[]; observation?: string };

const ENDINGS: Record<string, string> = { goal_reached: "목표 도달", max_steps: "최대 단계 도달", timeout: "시간 초과", stopped: "중단됨" };

export function evidenceOf(chunk: MemoryFinding): Evidence {
  const raw = chunk.body ?? "";
  const start = raw.indexOf("Evidence:");
  const none: Evidence = { recorded: false, route: [], techniques: [] };
  if (start < 0) return none;
  const parts = raw.slice(start).split(/;\s+(?=(?:Route|Techniques|Observation):)/);
  const first = parts[0]!.replace(/^Evidence:\s*/, "").trim();
  if (first === "not recorded") return none;
  const found: Evidence = { recorded: true, route: [], techniques: [] };
  if (!first.startsWith("no request recorded")) {
    const match = /^(.*?)\s*\(step (\d+)(?: of (\d+))?(?:, ([^)]*))?\)$/.exec(first);
    found.request = match ? `${match[1]} · ${match[3] ? `${match[2]}/${match[3]}단계` : `${match[2]}단계`}${match[4] ? ` · ${ENDINGS[match[4]] ?? match[4]}` : ""}` : first;
  }
  for (const part of parts.slice(1)) {
    if (part.startsWith("Route:")) found.route = part.slice(6).split(" > ").map((item) => item.trim()).filter(Boolean);
    else if (part.startsWith("Techniques:")) found.techniques = part.slice(11).split(/,\s+(?=T\d)/).map((item) => item.trim()).filter(Boolean);
    else if (part.startsWith("Observation:")) found.observation = part.slice(12).trim();
  }
  return found;
}

/** Where a chunk's weakness sits in the three frameworks the console speaks: its CWE, its OWASP Top 10 category, and the ATT&CK techniques of the Run. */
export type ChunkLinks = {
  cwe: { id: string; name: string | null } | null;
  owasp: { id: string; code: string; name: string | null } | null;
  attack: Array<{ id: string; name: string | null }>;
};

export function linksOf(chunk: MemoryFinding): ChunkLinks {
  const cwe = cweOf(chunk);
  return {
    cwe: cwe ? { id: cwe, name: cweTitle(cwe) } : null,
    owasp: chunk.owasp_id ? { id: chunk.owasp_id, code: chunk.owasp_id.split(":")[0] ?? chunk.owasp_id, name: owaspTitle(chunk.owasp_id, chunk.owasp_name) } : null,
    attack: (chunk.technique_id ?? "").split(",").map((id) => id.trim()).filter(Boolean).map((id) => ({ id, name: techniqueTitle(id) })),
  };
}

/** `CWE-639 · A01 · T1530 · T1190`: the identifiers on one line. */
export function linkLine(links: ChunkLinks): string {
  return [links.cwe?.id, links.owasp?.code, ...links.attack.map((item) => item.id)].filter(Boolean).join(" · ");
}

/** The same with each name, for a tooltip and for searching. */
export function linkNames(links: ChunkLinks): string {
  return [links.cwe && [links.cwe.id, links.cwe.name].filter(Boolean).join(" "), links.owasp && [links.owasp.code, links.owasp.name].filter(Boolean).join(" "), ...links.attack.map((item) => [item.id, item.name].filter(Boolean).join(" "))].filter(Boolean).join(" · ");
}

export function relTime(iso?: string | null): string {
  if (!iso) return "—";
  const days = (Date.now() - new Date(iso).getTime()) / 86_400_000;
  if (days < 1) return "오늘";
  if (days < 2) return "어제";
  if (days < 7) return `${Math.floor(days)}일 전`;
  if (days < 30) return `${Math.floor(days / 7)}주 전`;
  return `${Math.floor(days / 30)}개월 전`;
}

export function absTime(iso?: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("ko-KR", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

/** What the agent would be given for this chunk: the fields as the harness lays them out. */
export function contextOf(chunk: MemoryFinding): string {
  const body = bodyOf(chunk);
  const evidence = chunk.body?.includes("Evidence:") ? chunk.body.slice(chunk.body.indexOf("Evidence:")).trim() : "";
  return [
    `[Finding] ${chunk.title}`,
    chunk.severity && `Severity:    ${chunk.severity}`,
    cweOf(chunk) && `CWE:         ${cweOf(chunk)}`,
    chunk.technique_id && `Technique:   ${chunk.technique_id}`,
    chunk.environment && `Environment: ${chunk.environment}`,
    chunk.scenario && `Scenario:    ${chunk.scenario}`,
    evidence && evidence !== "Evidence: not recorded" && `How it was confirmed: ${evidence}`,
    body && `\nDetails:\n${body}`,
  ].filter(Boolean).join("\n");
}
