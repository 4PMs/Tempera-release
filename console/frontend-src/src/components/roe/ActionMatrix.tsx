import { Fragment } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { accessName, actionName, POLICY_DECISION_LABEL, STRICTNESS, stricter, type ActionRule, type Decision, type ScopeRule } from "./model";
import { Mark } from "./RoeSimulator";

/** The actions in the order a test goes: looking, then the web and accounts, then getting in, then what it does to the target. */
const GROUPS: [string, string[]][] = [
  ["정찰·스캔", ["passive_recon", "port_scan", "vulnerability_scan"]],
  ["웹·계정", ["web_api_test", "credential_testing", "credential_spraying"]],
  ["침투·권한", ["exploit_execution", "code_execution", "privilege_escalation", "lateral_movement", "persistence"]],
  ["영향·데이터", ["configuration_change", "sensitive_data_read", "data_exfiltration", "service_disruption"]],
];

const WORD = POLICY_DECISION_LABEL;
const VERDICT = { allow: "allow", require_approval: "hold", deny: "deny" } as const;
const NEXT: Record<Decision, Decision> = { allow: "require_approval", require_approval: "deny", deny: "allow" };

/** What a target's own rule can be set to for an action the RoE gives as `given`: nothing, or something stricter. */
const choices = (given: Decision | undefined): (Decision | undefined)[] => [undefined, ...(["require_approval", "deny"] as Decision[]).filter((option) => given == null || STRICTNESS[option] > STRICTNESS[given])];

/**
 * Who may do what, as one grid (the roles-by-actions grid of Cerbos's policy generator): a row per action, a column for the RoE as a whole
 * and one for each target. A cell of the first column sets what the RoE gives; a cell of a target holds that target to less. The mark is
 * what the action comes to there, and a target held tighter than the RoE shows it.
 */
export function ActionMatrix({ actionRules, scopeRules, readonly, onChange }: {
  actionRules: ActionRule[]; scopeRules: ScopeRule[]; readonly: boolean;
  onChange: (patch: { action_rules?: ActionRule[]; scope_rules?: ScopeRule[] }) => void;
}) {
  const columns = scopeRules.map((rule, index) => ({ rule, index })).filter(({ rule }) => rule.value.trim());
  const given = (action: string) => actionRules.find((rule) => rule.action === action)?.decision;
  const setGiven = (action: string, decision: Decision) => onChange({ action_rules: actionRules.some((rule) => rule.action === action) ? actionRules.map((rule) => (rule.action === action ? { ...rule, decision } : rule)) : [...actionRules, { action, decision }] });
  const setOwn = (index: number, action: string, decision: Decision | undefined) => onChange({
    scope_rules: scopeRules.map((rule, at) => {
      if (at !== index) return rule;
      const next = { ...(rule.actions ?? {}) };
      if (decision) next[action] = decision; else delete next[action];
      return { ...rule, actions: Object.keys(next).length > 0 ? next : undefined };
    }),
  });

  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full border-collapse text-sm">
        <thead><tr className="border-b border-border text-left text-xs text-muted-foreground">
          <th className="px-3 py-2 font-medium">{t("행위")}</th>
          <th className="w-28 px-3 py-2 font-medium text-foreground">{t("전체 규칙")}</th>
          {columns.map(({ rule, index }) => (
            <th key={index} className="min-w-32 px-3 py-2 font-medium">
              <span className="block truncate font-mono text-foreground" title={rule.value}>{rule.value}</span>
              <span className="block">{rule.access_level === "excluded" ? t("제외") : t(accessName(rule.access_level))}</span>
            </th>
          ))}
        </tr></thead>
        <tbody>
          {GROUPS.map(([group, ids]) => (<Fragment key={group}><tr className="bg-secondary/40"><th colSpan={2 + columns.length} className="px-3 py-1 text-left text-xs font-medium text-muted-foreground">{t(group)}</th></tr>{ids.map((id) => {
            const name = actionName(id);
            const base = given(id);
            return (
              <tr key={id} className="border-b border-border last:border-b-0">
                <td className="px-3 py-1">{t(name)}</td>
                <td className="px-1 py-0.5">
                  <button type="button" disabled={readonly} aria-label={`${t(actionName(id))} · ${t("전체 규칙")} · ${base ? t(WORD[base]) : t("규칙 없음")}`} title={t("누를 때마다 허용 → 사전 승인 → 금지")}
                    onClick={() => setGiven(id, base ? NEXT[base] : "allow")}
                    className="flex h-8 w-full items-center gap-2 rounded-md border-0 bg-transparent px-2 text-left text-xs shadow-none enabled:hover:bg-accent disabled:opacity-60">
                    {base ? <Mark verdict={VERDICT[base]} /> : <span className="size-4" />}<span>{base ? t(WORD[base]) : t("규칙 없음")}</span>
                  </button>
                </td>
                {columns.map(({ rule, index }) => {
                  const own = rule.actions?.[id];
                  const effective = stricter(base, own);
                  const locked = readonly || rule.access_level === "excluded" || base === "deny" || base == null;
                  const options = choices(base);
                  const nextOwn = options[(options.indexOf(own) + 1) % options.length];
                  return (
                    <td key={index} className="px-1 py-0.5">
                      <button type="button" disabled={locked} aria-label={`${rule.value} · ${t(actionName(id))} · ${effective ? t(WORD[effective]) : t("규칙 없음")}${own ? ` (${t("대상별 규칙")})` : ""}`}
                        title={locked ? undefined : t("누르면 이 대상만 더 엄격하게")} onClick={() => setOwn(index, id, nextOwn)}
                        className={cn("grid h-8 w-full place-items-center rounded-md border-0 bg-transparent p-0 shadow-none enabled:hover:bg-accent", own && "bg-secondary ring-1 ring-foreground/40", rule.access_level === "excluded" && "opacity-40")}>
                        {rule.access_level === "excluded" ? <Mark verdict="deny" /> : effective ? <Mark verdict={VERDICT[effective]} /> : <span className="size-4" />}
                      </button>
                    </td>
                  );
                })}
              </tr>
            );
          })}</Fragment>))}
        </tbody>
      </table>
    </div>
  );
}
