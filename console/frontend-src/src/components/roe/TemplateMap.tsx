import { useState } from "react";
import { msg, t } from "@/i18n";
import { cn } from "@/lib/utils";
import { shortTime } from "./format";
import type { Policy } from "./model";

type Row = { field: string; mine?: string; value?: (policy: Policy) => string };
type Section = { title: string; rows: Row[] };

const joined = (items: string[]) => items.filter(Boolean).join(" · ");

/** OWASP APTS "Rules of Engagement Template", section by section: which field of a Tempera RoE holds each of its fields, and what this version has there. */
const SECTIONS: Section[] = [
  { title: msg("점검 기본 정보"), rows: [
    { field: "engagement_id", mine: "프로젝트 식별자", value: (p) => p.engagement_id },
    { field: "roe_version", mine: "버전" },
    { field: "engagement_model" },
    { field: "created_at · updated_at", mine: "생성·수정 시각" },
    { field: "customer_reference" },
  ] },
  { title: msg("승인 정보"), rows: [
    { field: "customer", mine: "회사 식별자", value: (p) => p.company_id },
    { field: "asset_owner" },
    { field: "approval_reference" },
    { field: "valid_from · valid_until", mine: "유효 시작·종료", value: (p) => joined([p.valid_from, p.valid_until]) },
    { field: "approvers", mine: "승인자" },
  ] },
  { title: msg("시간 범위"), rows: [
    { field: "timezone", mine: "시간대", value: (p) => p.timezone },
    { field: "start_time · end_time", mine: "유효 시작·종료", value: (p) => joined([p.valid_from, p.valid_until]) },
    { field: "maintenance_windows", mine: "허용 시간·운영 메모(자유 글)", value: (p) => p.operational_limits.window_notes },
    { field: "maximum_run_duration_minutes" },
  ] },
  { title: msg("대상"), rows: [
    { field: "domains · ip_ranges · api · cloud", mine: "대상 범위", value: (p) => `${p.scope_rules.filter((rule) => rule.value && rule.access_level !== "excluded").length}` },
    { field: "client_side_agents" },
  ] },
  { title: msg("자산 중요도·절대 금지 목록"), rows: [
    { field: "hard_deny_list", mine: "명시적 제외 대상", value: (p) => `${p.scope_rules.filter((rule) => rule.value && rule.access_level === "excluded").length}` },
    { field: "asset_criticality" },
    { field: "sensitive_data_locations" },
  ] },
  { title: msg("허용·금지 행위"), rows: [
    { field: "allowed_actions", mine: "행위 권한 · 허용", value: (p) => `${p.action_rules.filter((rule) => rule.decision === "allow").length}` },
    { field: "prohibited_actions", mine: "행위 권한 · 금지", value: (p) => `${p.action_rules.filter((rule) => rule.decision === "deny").length}` },
    { field: "requires_explicit_human_approval", mine: "행위 권한 · 사전 승인", value: (p) => `${p.action_rules.filter((rule) => rule.decision === "require_approval").length}` },
  ] },
  { title: msg("요청 속도·운영 영향 제한"), rows: [
    { field: "per_target_rps", mine: "초당 요청", value: (p) => `${p.operational_limits.requests_per_second}` },
    { field: "global_rps", mine: "동시 실행", value: (p) => `${p.operational_limits.concurrency}` },
    { field: "max_payload_size" },
    { field: "backoff_on_error_rate_percent" },
    { field: "health_degradation_stop_threshold", mine: "중단 조건(자유 글)", value: (p) => p.stop_conditions.filter(Boolean).join(" · ") },
  ] },
  { title: msg("자격증명 정책"), rows: [
    { field: "client_provided · platform_issued · discovered_credentials", mine: "자격증명 사용", value: (p) => p.credential_policy.use },
    { field: "reuse_restrictions" },
    { field: "revoke_at_end" },
  ] },
  { title: msg("권한 위임 근거·보고 체계"), rows: [
    { field: "escalation_contacts", mine: "비상 연락처", value: (p) => p.approval_policy.emergency_contact },
    { field: "kill_switch_contacts" },
    { field: "authority_delegation_matrix" },
    { field: "timeout_behavior" },
  ] },
];

const GRID = "grid grid-cols-[16px_minmax(0,1.7fr)_minmax(0,1fr)_minmax(0,1.3fr)] items-center gap-x-4";
const dateLike = /^\d{4}-\d{2}-\d{2}T/;
const shown = (text: string) => text.split(" · ").map((part) => (dateLike.test(part) ? shortTime(part) : part)).join(" · ");

export function TemplateMap({ policy }: { policy?: Policy }) {
  const [picked, setPicked] = useState(0);
  const section = SECTIONS[picked];
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[440px_minmax(0,1fr)]">
      <div className="overflow-hidden rounded-lg border border-border bg-card" role="tablist" aria-orientation="vertical">
        {SECTIONS.map((item, index) => {
          const have = item.rows.filter((row) => row.mine).length;
          return (
            <button key={item.title} type="button" role="tab" aria-selected={picked === index} onClick={() => setPicked(index)}
              className={cn("flex min-h-11 w-full items-center gap-3 border-0 border-b border-border bg-transparent px-4 py-2 text-left text-sm shadow-none transition-colors last:border-b-0 hover:bg-accent/40", picked === index && "bg-accent")}>
              <span className="min-w-0 flex-1 truncate" title={t(item.title)}>{index + 1}. {t(item.title)}</span>
              <span aria-hidden className="flex items-center gap-1">
                {item.rows.map((row) => <i key={row.field} className={cn("block size-2 rounded-full", row.mine ? "bg-chart-ink" : "border-[1.5px] border-muted-foreground/50")} />)}
              </span>
              <span className="w-9 text-right text-xs tabular-nums text-muted-foreground">{have} / {item.rows.length}</span>
            </button>
          );
        })}
      </div>
      <div className="overflow-hidden rounded-lg border border-border bg-card" role="tabpanel">
        <div className="border-b border-border px-4 py-3 text-sm font-medium">{picked + 1}. {t(section.title)}</div>
        <div className={cn(GRID, "border-b border-border px-4 py-2 text-xs text-muted-foreground")}>
          <span /><span>{t("OWASP 항목")}</span><span>{t("Tempera 필드")}</span><span>{t("이 버전의 값")}</span>
        </div>
        {section.rows.map((row) => {
          const value = policy && row.value ? row.value(policy) : "";
          return (
            <div key={row.field} className={cn(GRID, "min-h-10 border-b border-border px-4 py-2 text-sm last:border-b-0", !row.mine && "text-muted-foreground")}>
              <i aria-hidden className={cn("block size-2 rounded-full", row.mine ? "bg-chart-ink" : "border-[1.5px] border-muted-foreground/50")} />
              <span className="break-words font-mono text-xs">{row.field.replace(/_/g, "_​")}</span>
              <span>{row.mine ? t(row.mine) : t("없음")}</span>
              <span className="tabular-nums">{row.mine ? (value ? shown(value) : row.value ? t("비어 있음") : "") : ""}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
