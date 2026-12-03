import { PHASES, defaultImpact, techniqueMeta, withRole, withTag, type RoleId } from "./techniqueMeta.ts";

/** Starting points for a web attack scenario: chains of library techniques that pass the builder's own checks, so a template can be saved after the operator fills in the procedure. */
export type TemplateStep = { technique: string; phase?: (typeof PHASES)[number]; role?: RoleId };
export type ScenarioTemplate = { id: string; title: string; objective: string; steps: TemplateStep[] };

export const TEMPLATES: ScenarioTemplate[] = [
  { id: "auth-to-data", title: "인증 우회에서 데이터 접근까지", objective: "일반 사용자 권한에서 다른 사용자의 데이터까지 도달하는지 확인한다",
    steps: [{ technique: "csrf", phase: "Initial Access", role: "web" }, { technique: "object-authorization-bypass", role: "api" }, { technique: "jwt-claim-forgery", role: "api" }, { technique: "sql-injection", phase: "Collection", role: "database" }] },
  { id: "injection-chain", title: "입력값 인젝션 체인 (OWASP A03)", objective: "입력값 검증 부재가 서버 내부 실행으로 이어지는지 확인한다",
    steps: [{ technique: "xss", role: "web" }, { technique: "os-command-injection", role: "service" }, { technique: "path-traversal", role: "service" }, { technique: "exposed-secret-use", role: "service" }] },
  { id: "ssrf-internal", title: "SSRF로 내부 서비스 탐색", objective: "서버 측 요청 위조로 내부 서비스와 비밀값에 닿는지 확인한다",
    steps: [{ technique: "open-redirect", role: "web" }, { technique: "ssrf", role: "service" }, { technique: "exposed-secret-use", role: "service" }, { technique: "path-traversal", phase: "Collection", role: "service" }] },
  { id: "upload-rce", title: "파일 업로드로 코드 실행", objective: "업로드 검증 우회가 서버 코드 실행으로 이어지는지 확인한다",
    steps: [{ technique: "unrestricted-file-upload", phase: "Initial Access", role: "web" }, { technique: "os-command-injection", role: "service" }] },
  { id: "account-takeover", title: "계정 탈취", objective: "계정 복구와 재전송 방어의 허점으로 다른 사용자 계정을 장악하는지 확인한다",
    steps: [{ technique: "weak-account-recovery", phase: "Initial Access", role: "web" }, { technique: "object-authorization-bypass", role: "api" }, { technique: "replay-protection-bypass", role: "api" }] },
  { id: "xxe-files", title: "XML 외부 엔터티로 내부 파일 읽기", objective: "XML 처리 취약점이 서버 내부 파일 노출로 이어지는지 확인한다",
    steps: [{ technique: "http-parameter-pollution", phase: "Initial Access", role: "web" }, { technique: "xxe", role: "service" }, { technique: "path-traversal", phase: "Collection", role: "service" }] },
  { id: "nosql-ldap-auth", title: "NoSQL·LDAP 인젝션으로 인증 우회", objective: "질의 인젝션이 인증 판단을 우회하는지 확인한다",
    steps: [{ technique: "open-redirect", phase: "Initial Access", role: "web" }, { technique: "nosql-injection", role: "api" }, { technique: "ldap-injection", role: "service" }, { technique: "jwt-claim-forgery", role: "api" }] },
  { id: "deserial-rce", title: "역직렬화로 서버 내부 실행", objective: "안전하지 않은 역직렬화가 서버 내부 실행과 비밀값 노출로 이어지는지 확인한다",
    steps: [{ technique: "xss", phase: "Initial Access", role: "web" }, { technique: "insecure-deserialization", role: "service" }, { technique: "exposed-secret-use", role: "service" }] },
  { id: "business-logic", title: "업무 로직과 권한 우회", objective: "업무 규칙 검증과 대량 할당의 허점으로 권한을 넘는지 확인한다",
    steps: [{ technique: "csrf", phase: "Initial Access", role: "web" }, { technique: "business-rule-validation-bypass", phase: "Privilege Escalation", role: "api" }, { technique: "mass-assignment", phase: "Privilege Escalation", role: "api" }, { technique: "unauthenticated-data-disclosure", phase: "Collection", role: "api" }] },
  { id: "jwt-forgery", title: "JWT 토큰 위조로 권한 상승", objective: "토큰 서명과 클레임 검증이 약해 권한이 위조되는지 확인한다",
    steps: [{ technique: "open-redirect", phase: "Initial Access", role: "web" }, { technique: "jwt-algorithm-confusion", phase: "Credential Access", role: "api" }, { technique: "jwt-claim-forgery", phase: "Credential Access", role: "api" }, { technique: "object-authorization-bypass", phase: "Collection", role: "api" }] },
  { id: "cache-clickjacking", title: "웹 캐시 오염과 클릭재킹", objective: "화면 계층의 허점이 다른 사용자에게 번지는지 확인한다",
    steps: [{ technique: "clickjacking", phase: "Initial Access", role: "web" }, { technique: "web-cache-poisoning", phase: "Execution", role: "web" }, { technique: "xss", phase: "Execution", role: "web" }] },
  { id: "zip-slip", title: "압축 파일 경로 이탈", objective: "업로드한 압축 파일이 허용되지 않은 경로에 풀리는지 확인한다",
    steps: [{ technique: "unrestricted-file-upload", phase: "Initial Access", role: "web" }, { technique: "zip-slip", phase: "Execution", role: "service" }, { technique: "path-traversal", phase: "Collection", role: "service" }] },
  { id: "policy-bypass", title: "내부 API 질의 정책 우회", objective: "질의 정책 검증을 우회해 허용되지 않은 데이터를 읽는지 확인한다",
    steps: [{ technique: "http-parameter-pollution", phase: "Initial Access", role: "web" }, { technique: "query-policy-bypass", phase: "Privilege Escalation", role: "api" }, { technique: "unauthenticated-data-disclosure", phase: "Collection", role: "api" }] },
  { id: "weak-crypto", title: "약한 암호화와 코드 위조", objective: "예측 가능한 코드와 약한 암호화로 인증 정보를 위조하는지 확인한다",
    steps: [{ technique: "open-redirect", phase: "Initial Access", role: "web" }, { technique: "weak-cryptography-assessment", phase: "Credential Access", role: "api" }, { technique: "predictable-code-forgery", phase: "Credential Access", role: "api" }, { technique: "missing-current-credential-verification", phase: "Credential Access", role: "api" }] },
  { id: "supply-chain", title: "의존성 공급망 오염", objective: "의존성 혼동으로 들어온 코드가 비밀값에 닿는지 확인한다",
    steps: [{ technique: "dependency-typosquatting", phase: "Initial Access", role: "web" }, { technique: "exposed-secret-use", phase: "Collection", role: "service" }] },
];

/** The steps of a template, for the techniques the library has; the ones it lacks are counted so the operator is told. */
export function templateSteps(template: ScenarioTemplate, available: Set<string>, label: (id: string) => string) {
  const steps = template.steps.filter((item) => available.has(item.technique)).map((item) => {
    const meta = techniqueMeta(item.technique, label(item.technique));
    return { id: crypto.randomUUID(), name: label(item.technique), from_asset_id: "", to_asset_id: "", asset_id: "", technique_id: item.technique, variant_id: "", phase: item.phase ?? meta.phase, tags: withTag(withRole([], item.role ?? meta.role), "impact:", defaultImpact(item.technique)), description: "", observation: "", requirements: "" };
  });
  return { steps, skipped: template.steps.length - steps.length };
}
