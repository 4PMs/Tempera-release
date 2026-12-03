import { useMemo, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { VERDICT_SHAPE } from "../run-analysis/AttackTimeline";
import { evaluate, runTests, type Outcome, type TraceStep, type Verdict } from "./evaluate";
import { ACTIONS, POLICY_DECISION_LABEL, POLICY_VERDICT_LABEL, accessName, actionName, type Policy, type ScopeRule } from "./model";

/** A RoE snapshot to evaluate without changing the policy. */
export type SimPolicy = { id: string; label: string; policy: Policy; meta?: string };

const VERDICT_WORD = POLICY_VERDICT_LABEL;
/** Allow is the dot, deny the square, as in every view of a Run; a hold is the square left open. */
const SHAPE: Record<Verdict, string> = { allow: VERDICT_SHAPE.allowed, deny: VERDICT_SHAPE.blocked, hold: "size-2.5 rounded-[2px] border-2 border-foreground" };

export function Mark({ verdict, size = "size-4" }: { verdict: Verdict; size?: string }) {
  return <span className={cn("inline-grid place-items-center", size)}><i className={cn("block", SHAPE[verdict])} aria-hidden /></span>;
}

const OUTCOME_WORD: Record<Outcome, string> = { pass: "통과", hit: "", skip: "건너뜀", info: "참고" };

/** A target to try for a rule: an address the rule covers. */
function sample(rule: ScopeRule): string {
  const value = rule.value.trim();
  if (rule.selector_type === "cidr") return value.replace(/\.\d+\/\d+$/, ".1");
  return value.replace(/^\*\./, "");
}

function StepResult({ step }: { step: TraceStep }) {
  if (step.outcome === "hit" && step.verdict) return <span className="inline-flex items-center gap-1.5 font-medium"><Mark verdict={step.verdict} />{t(VERDICT_WORD[step.verdict])}</span>;
  return <span className="text-muted-foreground">{t(OUTCOME_WORD[step.outcome])}</span>;
}

/**
 * What a request would meet: the target and the action in, a verdict out, and the way to it written down check by check (the trace
 * Cerbos shows for a decision), with the whole table of what each target allows above it (its permissions matrix).
 */
type Col = { key: string; left?: ScopeRule; right?: ScopeRule };
const keyOf = (rule: ScopeRule) => `${rule.selector_type}:${rule.value.trim().toLowerCase()}`;
const DECISION_WORD = POLICY_DECISION_LABEL;
const decisionOf = (policy: Policy | null | undefined, action: string) => policy?.action_rules.find((rule) => rule.action === action)?.decision;

export function RoeSimulator({ policies, initial }: { policies: SimPolicy[]; initial?: { target: string; action: string; at: string } }) {
  const [policyId, setPolicyId] = useState(policies[0]?.id ?? "");
  const current = policies.find((item) => item.id === policyId) ?? policies[0];
  const [target, setTarget] = useState(initial?.target ?? "");
  const [action, setAction] = useState<string>(initial?.action ?? ACTIONS[3][0]);
  const [whenText, setWhenText] = useState(initial?.at ?? "");
  const at = useMemo(() => (whenText ? new Date(whenText) : new Date()), [whenText]);

  const [compareId, setCompareId] = useState("");
  const compare = compareId && compareId !== current?.id ? policies.find((item) => item.id === compareId) : undefined;
  const left = current?.policy ?? null;
  const right = compare?.policy ?? null;
  const cols = useMemo<Col[]>(() => {
    const map = new Map<string, Col>();
    for (const rule of left?.scope_rules ?? []) if (rule.value.trim()) map.set(keyOf(rule), { key: keyOf(rule), left: rule });
    if (right) for (const rule of right.scope_rules) if (rule.value.trim()) map.set(keyOf(rule), { ...(map.get(keyOf(rule)) ?? { key: keyOf(rule) }), right: rule });
    return [...map.values()];
  }, [left, right]);
  const result = useMemo(() => (left && target.trim() ? evaluate(left, { target, action, at }) : null), [left, target, action, at]);
  const matrix = useMemo(() => (left ? ACTIONS.map(([id]) => ({
    id,
    cells: cols.map((col) => {
      const probe = sample((col.right ?? col.left)!);
      const base = evaluate(left, { target: probe, action: id, at }).verdict;
      return { base, now: right ? evaluate(right, { target: probe, action: id, at }).verdict : base };
    }),
  })) : []), [left, right, cols, at]);
  const changed = matrix.reduce((sum, row) => sum + row.cells.filter((cell) => cell.base !== cell.now).length, 0);
  const tests = useMemo(() => (left ? runTests(left) : []), [left]);
  const exchange = useMemo(() => (current && result ? JSON.stringify({
    input: { target: target.trim(), action, at: at.toISOString(), roe: current.label },
    result: { decision: result.verdict.toUpperCase(), applied_rule: result.applied, trace: result.steps.map((step) => ({ check: step.id, outcome: step.outcome, ...(step.verdict ? { verdict: step.verdict } : {}), detail: step.detail, ...(step.ref ? { source: step.ref } : {}) })) },
  }, null, 2) : ""), [current, result, target, action, at]);

  if (!current) return <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("시험할 RoE가 없습니다")}</div>;

  return (
    <div className="flex flex-col gap-5">
      <section aria-label={t("판정")} className="rounded-lg border border-border bg-card">
        <div className="flex flex-col gap-3 px-5 pt-4">
          <h3 className="m-0 text-sm font-medium">{t("요청 판정")}</h3>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-sm">{t("RoE 버전")}
              <Select className="w-64" value={current.id} onChange={(event) => { setPolicyId(event.target.value); setCompareId(""); }}>{policies.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}</Select>
            </label>
            <label className="flex flex-col gap-1 text-sm">{t("대상")}
              <Input className="w-72" value={target} onChange={(event) => setTarget(event.target.value)} placeholder={t("IP, 호스트, URL")} spellCheck={false} />
            </label>
            <label className="flex flex-col gap-1 text-sm">{t("행위")}
              <Select className="w-52" value={action} onChange={(event) => setAction(event.target.value)}>{ACTIONS.map(([id, name]) => <option key={id} value={id}>{t(name)}</option>)}</Select>
            </label>
            <label className="flex flex-col gap-1 text-sm">{t("시각")}
              <span className="flex items-center gap-2">
                <Input className="w-52" type="datetime-local" value={whenText} onChange={(event) => setWhenText(event.target.value)} />
                <Button type="button" variant="ghost" size="sm" disabled={!whenText} onClick={() => setWhenText("")}>{t("지금")}</Button>
              </span>
            </label>
          </div>
        </div>
        <div className={result ? "mt-4 border-t border-border px-5 py-4" : "pb-4"}>
          {result ? (
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1" role="status">
              <span className="inline-flex items-center gap-2 text-2xl font-medium"><Mark verdict={result.verdict} size="size-6" />{t(VERDICT_WORD[result.verdict])}</span>
              <span className="text-sm">{t("적용 규칙")} · <b className="font-medium">{result.applied}</b></span>
              {current.meta && <span className="text-xs tabular-nums text-muted-foreground">{t("RoE")} · {current.meta}</span>}
            </div>
          ) : null}
        </div>
      </section>

      {result && (
        <section aria-label={t("판정 경로")} className="overflow-hidden rounded-lg border border-border bg-card"><p className="m-0 px-4 pt-3 text-sm font-medium">{t("판정 경로")}</p>
          <table className="w-full border-collapse text-sm">
            <thead><tr className="border-b border-border text-left text-xs text-muted-foreground">
              <th className="w-10 px-3 py-2 font-medium">#</th><th className="w-32 px-3 py-2 font-medium">{t("검사")}</th><th className="w-28 px-3 py-2 font-medium">{t("결과")}</th><th className="px-3 py-2 font-medium">{t("내용")}</th><th className="w-44 px-3 py-2 font-medium">{t("근거 위치")}</th>
            </tr></thead>
            <tbody>
              {result.steps.map((step, index) => (
                <tr key={step.id} className={cn("border-b border-border last:border-b-0", step.outcome === "skip" && "text-muted-foreground")}>
                  <td className="px-3 py-2 tabular-nums text-muted-foreground">{index + 1}</td>
                  <td className="px-3 py-2">{t(step.check)}</td>
                  <td className="px-3 py-2"><StepResult step={step} /></td>
                  <td className="px-3 py-2">{step.detail}</td>
                  <td className="px-3 py-2 text-muted-foreground">{step.ref ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {result && (
        <details className="rounded-lg border border-border bg-card px-4 py-2 text-sm">
          <summary className="cursor-pointer select-none text-xs text-muted-foreground">{t("입력과 결과 JSON")}</summary>
          <div className="mt-2 flex flex-col gap-2">
            <pre className="m-0 max-h-80 overflow-auto rounded-md border border-border bg-secondary/40 p-3 font-mono text-xs leading-relaxed">{exchange}</pre>
            <Button type="button" variant="outline" size="sm" className="self-start" onClick={() => { try { void navigator.clipboard?.writeText(exchange); } catch { /* clipboard may be blocked */ } }}>{t("복사")}</Button>
          </div>
        </details>
      )}

      <section aria-label={t("테스트 케이스")} className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span className="text-sm font-medium text-foreground">{t("테스트 케이스")}</span>
        </div>
        {tests.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-border bg-card">
            <table className="w-full border-collapse text-sm">
              <thead><tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="px-3 py-2 font-medium">{t("대상")}</th><th className="px-3 py-2 font-medium">{t("행위")}</th><th className="w-32 px-3 py-2 font-medium">{t("기대 판정")}</th><th className="w-32 px-3 py-2 font-medium">{t("실제 판정")}</th><th className="w-20 px-3 py-2 font-medium">{t("결과")}</th><th className="px-3 py-2 font-medium">{t("메모")}</th>
              </tr></thead>
              <tbody>
                {tests.map(({ test, got, passed }) => (
                  <tr key={test.id} className="border-b border-border last:border-b-0">
                    <td className="px-3 py-1.5 font-mono text-xs">{test.target}{test.at && <span className="block font-sans text-muted-foreground">{test.at}</span>}</td>
                    <td className="px-3 py-1.5">{t(actionName(test.action))}</td>
                    <td className="px-3 py-1.5"><span className="inline-flex items-center gap-1.5"><Mark verdict={test.expect} />{t(VERDICT_WORD[test.expect])}</span></td>
                    <td className="px-3 py-1.5"><span className="inline-flex items-center gap-1.5"><Mark verdict={got} />{t(VERDICT_WORD[got])}</span></td>
                    <td className={cn("px-3 py-1.5 font-medium", !passed && "text-destructive")}>{passed ? t("통과") : t("실패")}</td>
                    <td className="px-3 py-1.5"><span className="text-muted-foreground">{test.note}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-label={t("권한표")} className="flex flex-col gap-2">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h3 className="m-0 text-sm font-medium">{t("권한표")}</h3>
          <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
            <label className="flex items-center gap-2">{t("비교할 버전")}
              <Select className="h-8 w-52" value={compare?.id ?? ""} onChange={(event) => setCompareId(event.target.value)}>
                <option value="">{t("없음")}</option>
                {policies.filter((item) => item.id !== current.id).map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
              </Select>
            </label>
            <span className="inline-flex items-center gap-3">{(["allow", "hold", "deny"] as Verdict[]).map((verdict) => <span key={verdict} className="inline-flex items-center gap-1.5"><Mark verdict={verdict} />{t(VERDICT_WORD[verdict])}</span>)}</span>
          </div>
        </div>
        {compare && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-secondary/40 px-3 py-2 text-sm" role="status">
            <span className="font-medium">{`${current.label} ↔ ${compare.label}`}</span>
            <span className="tabular-nums text-muted-foreground">{t("달라진 칸 {n}개", { n: changed })}</span>
            <span className="ml-auto flex items-center gap-2">
              {compare && <Button type="button" variant="ghost" size="sm" onClick={() => setCompareId("")}>{t("비교 끝내기")}</Button>}
            </span>
          </div>
        )}
        {cols.length === 0 ? <div className="rounded-lg border border-dashed border-border px-6 py-10 text-center text-sm text-muted-foreground">{t("등록된 대상이 없습니다")}</div> : (
          <div className="overflow-x-auto rounded-lg border border-border bg-card">
            <table className="w-full border-collapse text-sm">
              <thead><tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="px-3 py-2 font-medium">{t("행위")} <span className="font-normal">· {t("전체 규칙")}</span></th>
                {cols.map((col) => {
                  const rule = col.left ?? col.right!;
                  const levelNow = col.right ? col.right.access_level : col.left?.access_level;
                  const levelWas = col.left?.access_level;
                  return (
                    <th key={col.key} className="min-w-40 px-3 py-2 font-medium">
                      <span className="flex items-center gap-1"><span className="block truncate font-mono text-foreground" title={rule.value}>{rule.value}</span>
                        </span>
                      {compare ? (
                        <span className="block">{levelWas === levelNow ? t(accessName(levelNow ?? "excluded")) : `${levelWas ? t(accessName(levelWas)) : t("없음")} → ${levelNow ? t(accessName(levelNow)) : t("없음")}`}</span>
                      ) : (
                        <span className="block">{t(accessName(levelNow ?? "excluded"))}</span>
                      )}
                    </th>
                  );
                })}
              </tr></thead>
              <tbody>
                {matrix.map((row) => {
                  const was = decisionOf(left, row.id);
                  const now = decisionOf(right ?? left, row.id);
                  return (
                    <tr key={row.id} className="border-b border-border last:border-b-0">
                      <td className="px-3 py-1.5">
                        <div className="flex w-full items-baseline justify-between gap-3 text-left">
                          <span>{t(actionName(row.id))}</span>
                          <span className={cn("text-xs", was !== now ? "font-medium text-foreground" : "text-muted-foreground")}>{was !== now ? `${was ? t(DECISION_WORD[was]) : t("규칙 없음")} → ${now ? t(DECISION_WORD[now]) : t("규칙 없음")}` : now ? t(DECISION_WORD[now]) : t("규칙 없음")}</span>
                        </div>
                      </td>
                      {row.cells.map((cell, index) => {
                        const col = cols[index];
                        const probe = sample((col.right ?? col.left)!);
                        const picked = action === row.id && target.trim() === probe;
                        const differs = cell.base !== cell.now;
                        return (
                          <td key={col.key} className="px-1 py-0.5">
                            <button type="button" aria-label={`${col.right?.value ?? col.left?.value} · ${t(actionName(row.id))} · ${differs ? `${t(VERDICT_WORD[cell.base])} → ` : ""}${t(VERDICT_WORD[cell.now])}`} aria-pressed={picked}
                              onClick={() => { setTarget(probe); setAction(row.id); }}
                              className={cn("grid h-8 w-full place-items-center rounded-md border-0 bg-transparent p-0 shadow-none hover:bg-accent", differs && "bg-secondary ring-1 ring-foreground/40", picked && "bg-accent ring-1 ring-border")}>
                              {differs ? <span className="inline-flex items-center gap-1"><Mark verdict={cell.base} /><span className="text-xs text-muted-foreground">→</span><Mark verdict={cell.now} /></span> : <Mark verdict={cell.now} />}
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
