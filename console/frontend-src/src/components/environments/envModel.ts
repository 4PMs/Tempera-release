import { msg, t } from "../../i18n/index.ts";
import { BLOCKING_CHECKS } from "../run-start/scopeModel.ts";

/** Shapes of /api/environments/{name} and /readiness (console/backend/readiness.py, scope_rules.py). */
export type Stage = "production" | "staging" | "dev" | "lab";
export type ApprovalStatus = "draft" | "approved" | "revoked";
export type ApprovalState = ApprovalStatus | "expired" | "not_yet";
export type CheckStatus = "pass" | "warn" | "fail" | "skip";
export type ReadinessState = "ready" | "attention" | "blocked";
export type Tone = "success" | "danger" | "warning" | "info" | "neutral" | "brand" | "purple";

export type Window = { days: number[]; start: string; end: string; timezone: string };
export type Scope = { allowed: string[]; ports: string; window: Window | null; notes: string; host_count?: number; port_count?: number };
export type Approval = { status: ApprovalStatus; approved_by: string; approved_at: string; valid_from: string; valid_until: string; reference: string; state?: ApprovalState };
export type Contact = { name: string; role: string; email: string; phone: string };
export type Check = { id: string; status: CheckStatus; data: Record<string, unknown> };
export type Readiness = { environment: string; checked_at: string; state: ReadinessState; checks: Check[]; failed: string[]; warned: string[]; blocking: string[] };
export type RunRef = { run_id: string; scenario?: string | null; status?: string | null; started_at?: string | null; goal_success?: boolean | null; roe_compliant?: boolean | null };
export type ReconPort = { protocol: string; port: number; observed: boolean; observed_in: number[]; application?: string; http_status?: number; server?: string; title?: string };
export type ReconAsset = { id: string; name: string; address: string; asset_type: string; identity_kind: "ip" | "url" | "other"; source_kind: string; observed_via: string[]; ports: ReconPort[] };
export type EnvironmentDetail = {
  recon_assets?: ReconAsset[];
  recon_job?: { id: string; status: string; provider: string; model: string; target: string; seed_ip?: string; scan_count?: number; summary?: string; error?: string } | null;
  name: string; base_url: string; description: string; tenant: string; asset_type: string; tags: string[]; excluded_hosts: string[]; excluded_count: number; created_at: string; updated_at?: string | null;
  stage: Stage; scope: Scope; approval: Approval & { state: ApprovalState }; contacts: Contact[]; runs: RunRef[];
  readiness: { state: ReadinessState; failed: number; warned: number; blocking: string[]; checks: { id: string; status: CheckStatus }[] };
};

export const STAGES: Stage[] = ["production", "staging", "dev", "lab"];
export const STAGE_LABEL: Record<Stage, string> = { production: msg("운영"), staging: msg("스테이징"), dev: msg("개발"), lab: msg("랩") };
export const STAGE_TONE: Record<Stage, Tone> = { production: "brand", staging: "neutral", dev: "neutral", lab: "neutral" };

export const APPROVAL_LABEL: Record<ApprovalState, string> = { draft: msg("미승인"), approved: msg("승인됨"), revoked: msg("철회됨"), expired: msg("만료됨"), not_yet: msg("시작 전") };
// Green only for what is in force, red for what was agreed and no longer holds, grey for nothing agreed yet.
export const APPROVAL_TONE: Record<ApprovalState, Tone> = { draft: "neutral", approved: "success", revoked: "danger", expired: "danger", not_yet: "warning" };

export const READINESS_LABEL: Record<ReadinessState, string> = { ready: msg("준비됨"), attention: msg("확인 필요"), blocked: msg("시작 불가") };
export const READINESS_TONE: Record<ReadinessState, Tone> = { ready: "success", attention: "warning", blocked: "danger" };

export const CHECK_LABEL: Record<string, string> = {
  approval: msg("승인"), scope: msg("합의된 범위"), target_in_scope: msg("대상이 범위 안"), ports: msg("허용 포트"), window: msg("시험 가능 시간"),
  contact: msg("비상 연락처"), reachable: msg("대상 응답"), services: msg("플랫폼 서비스"),
};
/** The checks that keep an environment from "ready", worst first: the ones that refuse a Run, then the other failures, then the warnings. */
export function readinessReasons(readiness: { blocking: string[]; checks?: { id: string; status: CheckStatus }[] }): string[] {
  const of = (status: CheckStatus) => (readiness.checks ?? []).filter((check) => check.status === status).map((check) => check.id);
  return [...new Set([...readiness.blocking, ...of("fail"), ...of("warn")])];
}

/** "시작 불가 · 승인", "확인 필요 · 허용 포트 외 1": the state and the first reason, so the row says why instead of how many. */
export function readinessWords(state: ReadinessState, reasons: string[]): { text: string; title: string } {
  if (state === "ready" || reasons.length === 0) return { text: t(READINESS_LABEL[state]), title: "" };
  const names = reasons.map((id) => t(CHECK_LABEL[id] ?? id));
  return { text: `${t(READINESS_LABEL[state])} · ${names.length > 1 ? t("{name} 외 {n}", { name: names[0], n: names.length - 1 }) : names[0]}`, title: names.join(" · ") };
}

export const CHECK_STATUS_LABEL: Record<CheckStatus, string> = { pass: msg("통과"), warn: msg("확인"), fail: msg("실패"), skip: msg("해당 없음") };
export const CHECK_STATUS_TONE: Record<CheckStatus, Tone> = { pass: "success", warn: "warning", fail: "danger", skip: "neutral" };
/** Failed checks that refuse a Run (the server refuses the same ones). */
export const BLOCKING = BLOCKING_CHECKS;

export const DAY_LABEL = [msg("월"), msg("화"), msg("수"), msg("목"), msg("금"), msg("토"), msg("일")];
export const ASSET_LABEL: Record<string, string> = { docker: msg("컨테이너"), container: msg("컨테이너"), vm: "VM", pc: "PC", server: msg("서버"), "network-device": msg("네트워크 장비"), "mobile-device": msg("모바일 기기"), "mobile-application": msg("모바일 앱"), "web-app": msg("Web 앱"), api: "API", network: msg("네트워크"), service: msg("서비스"), other: msg("기타") };

/** The kinds the server accepts (`EnvironmentType`), with what the address field asks for each: a host for a machine, a URL for a web app, host:port for a service. */
export const ASSET_TYPES = [
  { value: "web-app", address: "URL", placeholder: "https://app.acme.com" },
  { value: "api", address: "기본 URL", placeholder: "https://api.acme.com/v1" },
  { value: "server", address: "IP / 호스트", placeholder: "10.20.30.40" },
  { value: "vm", address: "IP / 호스트", placeholder: "10.20.30.40" },
  { value: "pc", address: "IP / 호스트", placeholder: "10.20.30.41" },
  { value: "container", address: "호스트 : 포트", placeholder: "10.20.30.40:2375" },
  { value: "network-device", address: "장비 IP / 호스트", placeholder: "10.20.30.1" },
  { value: "mobile-device", address: "기기 참조", placeholder: "android-0123456789abcdef" },
  { value: "mobile-application", address: "패키지명", placeholder: "com.example.app" },
  { value: "network", address: "대표 IP / 호스트", placeholder: "10.20.30.1" },
  { value: "service", address: "호스트 : 포트", placeholder: "10.20.30.40:5432" },
  { value: "other", address: "IP / 호스트 / URL", placeholder: "10.20.30.40:8080" },
] as const;
/** What a new environment is unless said otherwise; the server's own default. */
export const DEFAULT_ASSET_TYPE = "web-app";

const text = (value: unknown) => (value == null ? "" : String(value));

/** The facts behind a check, in a line. The check says what they are; this only words them. */
export function checkDetail(check: Check): string {
  if (check.status === "skip") return "";
  const data = check.data;
  switch (check.id) {
    case "approval": {
      const state = data.state as ApprovalState;
      const parts = [t(APPROVAL_LABEL[state] ?? state)];
      if (data.valid_until) parts.push(`~ ${text(data.valid_until).slice(0, 10)}`);
      if (typeof data.days_left === "number") parts.push(t("{n}일 남음", { n: data.days_left }));
      return parts.join(" · ");
    }
    case "scope":
      if (Array.isArray(data.invalid)) return `${t("형식 오류")}: ${(data.invalid as string[]).join(", ")}`;
      return data.entries ? t("{n}개 항목 · {h}개 호스트", { n: Number(data.entries), h: Number(data.hosts ?? 0) }) : t("허용 대상이 없습니다");
    case "target_in_scope":
      return `${text(data.host)} · ${t({ allowed: "범위 안", excluded: "제외 대상", outside: "범위 밖", unknown: "범위와 비교할 수 없음" }[text(data.verdict)] ?? "")}`;
    case "ports":
      return data.invalid ? `${t("형식 오류")}: ${text(data.invalid)}` : `${text(data.port)} ∈ ${text(data.ports)}`;
    case "window":
      return data.next ? `${text(data.local)} · ${t("다음 시작")} ${text(data.next)}` : text(data.local);
    case "contact":
      return data.count ? t("{n}명", { n: Number(data.count) }) : t("연락 가능한 사람이 없습니다");
    case "reachable":
      return text(data.address);
    case "services":
      return Array.isArray(data.down) && data.down.length ? (data.down as string[]).join(", ") : "";
    default:
      return "";
  }
}

export const summarizeHosts = (entries: string[], limit = 70) => (entries.length > limit ? `${entries.slice(0, limit).join(", ")} […]` : entries.join(", "));

export function windowText(window: Window | null | undefined): string {
  if (!window || !window.days.length) return "";
  const days = [...window.days].sort().map((day) => t(DAY_LABEL[day] ?? String(day))).join("·");
  return `${days} ${window.start}–${window.end} (${window.timezone})`;
}
