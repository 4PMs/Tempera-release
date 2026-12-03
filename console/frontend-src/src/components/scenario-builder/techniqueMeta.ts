import { getLang, msg, t } from "../../i18n/index.ts";

/** The ATT&CK tactics a web attack moves through, in the order an intrusion goes through them. Stored in English (as the draft keeps them), shown in Korean in a Korean console. */
export const PHASES = ["Initial Access", "Execution", "Persistence", "Privilege Escalation", "Defense Evasion", "Credential Access", "Discovery", "Lateral Movement", "Collection", "Exfiltration", "Impact"] as const;
export type Phase = (typeof PHASES)[number];
const PHASE_KO: Record<Phase, string> = { "Initial Access": "초기 접근", Execution: "실행", Persistence: "지속", "Privilege Escalation": "권한 상승", "Defense Evasion": "방어 회피", "Credential Access": "자격 증명 접근", Discovery: "탐색", "Lateral Movement": "내부 이동", Collection: "수집", Exfiltration: "유출", Impact: "영향" };
export const phaseLabel = (phase: string): string => (getLang() === "ko" ? PHASE_KO[phase as Phase] ?? phase : phase);
export const phaseIndex = (phase: string): number => Math.max(0, PHASES.indexOf((phase || "Execution") as Phase));

/** What a step is aimed at, as a layer of a web application rather than a machine of one environment: the scenario then fits any environment that has the layer. */
export const ROLES = [
  { id: "external", label: msg("외부 사용자") },
  { id: "web", label: msg("웹 앱") },
  { id: "api", label: "API" },
  { id: "service", label: msg("내부 서비스") },
  { id: "database", label: msg("데이터베이스") },
] as const;
export type RoleId = (typeof ROLES)[number]["id"];
export const roleLabel = (role: string): string => t(ROLES.find((item) => item.id === role)?.label ?? role);

/** The role is kept in the step's tags so the draft model needs no new field. */
export const ROLE_TAG = "role:";
export const roleOf = (tags: string[] = []): RoleId => (tags.find((tag) => tag.startsWith(ROLE_TAG))?.slice(ROLE_TAG.length) as RoleId | undefined) ?? "web";
export const withRole = (tags: string[], role: RoleId): string[] => [...tags.filter((tag) => !tag.startsWith(ROLE_TAG)), `${ROLE_TAG}${role}`];
const SYSTEM_TAGS = [ROLE_TAG, "impact:", "detect:", "threat:", "finding:"];
/** The finding of one of our own Runs a step was added for. */
export const findingOf = (tags: string[] = []): string | undefined => tags.find((tag) => tag.startsWith("finding:"))?.slice(8);
/** The reported vulnerability (a KEV entry) a step was added for, kept with the step. */
export const threatOf = (tags: string[] = []): string | undefined => tags.find((tag) => tag.startsWith("threat:"))?.slice(7);
export const visibleTags = (tags: string[] = []): string[] => tags.filter((tag) => !SYSTEM_TAGS.some((prefix) => tag.startsWith(prefix)));
export const systemTags = (tags: string[] = []): string[] => tags.filter((tag) => SYSTEM_TAGS.some((prefix) => tag.startsWith(prefix)));
const tagValue = (tags: string[], prefix: string): string | undefined => tags.find((tag) => tag.startsWith(prefix))?.slice(prefix.length);
export const withTag = (tags: string[], prefix: string, value: string): string[] => [...tags.filter((tag) => !tag.startsWith(prefix)), `${prefix}${value}`];

/** What a step does to the target: a red team's rules of engagement are written in these terms, so each step says which one it is. */
export const IMPACTS = [{ id: "read", label: "읽기 전용" }, { id: "write", label: "데이터 변경" }, { id: "disrupt", label: "서비스 영향" }] as const;
export type ImpactId = (typeof IMPACTS)[number]["id"];
export const impactLabel = (impact: string): string => IMPACTS.find((item) => item.id === impact)?.label ?? impact;
export const impactOf = (tags: string[] = []): ImpactId => (tagValue(tags, "impact:") as ImpactId | undefined) ?? "read";
export const defaultImpact = (id: string): ImpactId => (/race|regex|redos|dos|bomb|flood/.test(id) ? "disrupt" : /upload|mass|deserial|command|business|zip|pollution/.test(id) ? "write" : "read");

/** Whether the blue team should see this step: the purple-team half of a scenario, per step. */
export const DETECTS = [{ id: "unknown", label: "미정" }, { id: "expected", label: "탐지돼야 함" }, { id: "none", label: "탐지 불필요" }] as const;
export type DetectId = (typeof DETECTS)[number]["id"];
export const detectLabel = (detect: string): string => DETECTS.find((item) => item.id === detect)?.label ?? detect;
export const detectOf = (tags: string[] = []): DetectId => (tagValue(tags, "detect:") as DetectId | undefined) ?? "unknown";

/** A scenario is not made of one environment's own exercises: a technique built for a single training app (WebGoat, Juice Shop…) is left out of the library. */
export const isGeneric = (id: string): boolean => !/^(webgoat|juice|dvwa|bwapp)/.test(id);

export type IconKey = "injection" | "web" | "key" | "authz" | "network" | "file" | "shell" | "recon" | "shield";
type Meta = { phase: Phase; role: RoleId; icon: IconKey };
const RULES: Array<[RegExp, Meta]> = [
  [/sql|nosql|query|orm|ldap/, { phase: "Execution", role: "database", icon: "injection" }],
  [/deserial|race|regex|redos|cache/, { phase: "Execution", role: "service", icon: "shell" }],
  [/recover|crypto|forgery|code/, { phase: "Credential Access", role: "api", icon: "key" }],
  [/disclosure|exposed|leak|dependency|typosquat/, { phase: "Collection", role: "api", icon: "file" }],
  [/xss|script/, { phase: "Initial Access", role: "web", icon: "injection" }],
  [/csrf|clickjack|redirect|cors/, { phase: "Initial Access", role: "web", icon: "web" }],
  [/jwt|token|session|replay/, { phase: "Credential Access", role: "api", icon: "key" }],
  [/credential|password|brute|secret|auth(?!oriz)/, { phase: "Credential Access", role: "service", icon: "key" }],
  [/authoriz|bola|idor|privilege|mass|business|object/, { phase: "Privilege Escalation", role: "api", icon: "authz" }],
  [/ssrf|network|port/, { phase: "Discovery", role: "service", icon: "network" }],
  [/upload|file|path|traversal/, { phase: "Execution", role: "web", icon: "file" }],
  [/command|shell|rce|deserial|xxe|template|ssti|xml/, { phase: "Execution", role: "service", icon: "shell" }],
  [/parameter|enum|discover|recon|scan/, { phase: "Discovery", role: "web", icon: "recon" }],
];
/** A first guess for where a technique sits, from its name: the author can change the tactic and the target. */
export function techniqueMeta(id: string, label = ""): Meta {
  const text = `${id} ${label}`.toLowerCase();
  return RULES.find(([pattern]) => pattern.test(text))?.[1] ?? { phase: "Initial Access", role: "web", icon: "shield" };
}

/** The login state a step needs before it can run: a pentest is a sequence of identities as much as of techniques. */
export const AUTH_STATES = [{ id: "", label: "지정 안 함" }, { id: "none", label: "비로그인" }, { id: "user", label: "일반 사용자" }, { id: "admin", label: "관리자" }, { id: "service", label: "서비스 계정" }] as const;
export const authLabel = (id: string | undefined): string => AUTH_STATES.find((item) => item.id === (id ?? ""))?.label ?? "";
