/**
 * The scenario as a chain of web-attack steps, and what makes a chain impossible. Pure functions, no React: the canvas draws it, the table lists it,
 * the tests read it. A step is a technique in a tactic aimed at a layer of the application (외부 사용자 → 웹 앱 → API → 서비스 → 데이터베이스); it follows
 * the step before it in the list. The rules are the ones any web target obeys, so a scenario that passes fits any environment that has the layers.
 */
import { t } from "../../i18n/index.ts";
import { phaseIndex, phaseLabel, roleLabel, type RoleId } from "./techniqueMeta.ts";

/** `label`, `code` and `column` are for a registered scenario, whose stages have a name but no technique: they set what the node says and where it sits. */
export type FlowStep = { cleanup?: string; id: string; technique_id?: string; phase?: string; role?: string; impact?: string; name?: string; description?: string; observation?: string; label?: string; code?: string; column?: number };
export type ProblemCode = "no-steps" | "no-access" | "jump" | "regress" | "duplicate" | "no-technique" | "no-description" | "no-observation" | "disruptive" | "roe-deny" | "roe-approval" | "roe-missing" | "no-cleanup";
/** What would mend a problem: aim the step at a layer that can follow the one before it, or put it where it can. */
export type Fix = { kind: "role"; role: RoleId } | { kind: "move"; to: number };
export type Problem = { code: ProblemCode; level: "error" | "warning"; stepId?: string; message: string; fixes?: Fix[] };

/** Where an attack can go next in a web application: it enters at the edge, goes in a layer at a time, and does not reach the data without passing the logic in front of it. */
export const MOVES: Record<RoleId, RoleId[]> = {
  external: ["external", "web", "api"],
  web: ["web", "api", "service"],
  api: ["api", "web", "service", "database"],
  service: ["service", "api", "database"],
  database: ["database", "service"],
};
const roleOf = (step: FlowStep): RoleId => (step.role as RoleId) || "web";

/** The roles a step may take after the one before it, with the reason for each it may not. */
export function nextRoles(previous: RoleId | undefined): Array<{ role: RoleId; reason: string | null }> {
  const from = previous ?? "external";
  return (Object.keys(MOVES) as RoleId[]).map((role) => ({ role, reason: MOVES[from].includes(role) ? null : t("{from}에서 바로 갈 수 없음", { from: roleLabel(from) }) }));
}

/** Everything that stops this chain from running, errors first. */
export function validateFlow(steps: FlowStep[]): Problem[] {
  const out: Problem[] = [];
  if (steps.length === 0) out.push({ code: "no-steps", level: "error", message: t("공격 단계가 없습니다") });
  let previous: RoleId = "external";
  let furthest = -1;
  let access = false;
  const seen = new Set<string>();
  steps.forEach((step, index) => {
    const role = roleOf(step);
    const label = `${index + 1}. ${step.technique_id ? step.technique_id : t("공격 기법 미지정")}`;
    if (!MOVES[previous].includes(role)) {
      const next = steps[index + 1] ? roleOf(steps[index + 1]!) : undefined;
      const open = MOVES[previous].filter((candidate) => candidate !== role);
      const fits = open.filter((candidate) => !next || MOVES[candidate].includes(next));
      const fixes: Fix[] = (fits.length > 0 ? fits : open).slice(0, 3).map((candidate) => ({ kind: "role", role: candidate }));
      // Or the step belongs earlier or later: the nearest place where the layer before it leads here and it leads on.
      const others = steps.filter((_, at) => at !== index);
      let nearest = -1;
      for (let place = 0; place <= others.length; place += 1) {
        if (place === index) continue;
        const before: RoleId = place === 0 ? "external" : roleOf(others[place - 1]!);
        const after = others[place] ? roleOf(others[place]!) : undefined;
        if (MOVES[before].includes(role) && (!after || MOVES[role].includes(after)) && (nearest < 0 || Math.abs(place - index) < Math.abs(nearest - index))) nearest = place;
      }
      if (nearest >= 0) fixes.push({ kind: "move", to: nearest });
      out.push({ code: "jump", level: "error", stepId: step.id, message: t("{step}: {from} → {to} 사이에 다른 대상의 단계가 필요합니다", { step: label, from: roleLabel(previous), to: roleLabel(role) }), fixes });
    }
    const phase = phaseIndex(step.phase ?? "");
    if (phase === 0) access = true;
    else if (!access) out.push({ code: "no-access", level: "error", stepId: step.id, message: t("{step}: {phase} 전술 전에 초기 접근 전술이 필요합니다", { step: label, phase: phaseLabel(step.phase ?? "Execution") }) });
    if (phase < furthest) out.push({ code: "regress", level: "warning", stepId: step.id, message: t("{step}: {phase}가 이미 지나온 전술보다 앞입니다", { step: label, phase: phaseLabel(step.phase ?? "Execution") }) });
    furthest = Math.max(furthest, phase);
    const key = `${step.technique_id}|${role}`;
    if (step.technique_id && seen.has(key)) out.push({ code: "duplicate", level: "error", stepId: step.id, message: t("{step}: 같은 대상에 같은 기법이 이미 있습니다", { step: label }) });
    seen.add(key);
    // A step that changes the target or disturbs it has to say how that is undone: an operator will be asked.
    if ((step.impact === "write" || step.impact === "disrupt") && !(step.cleanup ?? "").trim()) out.push({ code: "no-cleanup", level: "warning", stepId: step.id, message: t("{step}: 대상을 바꾸거나 영향을 주는 단계입니다. 정리 방법을 적으세요", { step: label }) });
    if (step.impact === "disrupt") out.push({ code: "disruptive", level: "warning", stepId: step.id, message: `${label}: 서비스에 영향을 줄 수 있습니다. 교전 규칙(RoE)이 허용하는지 확인하세요` });
    if (!step.technique_id) out.push({ code: "no-technique", level: "warning", stepId: step.id, message: t("{step}: 공격 기법을 고르세요", { step: label }) });
    if (!(step.description ?? "").trim()) out.push({ code: "no-description", level: "warning", stepId: step.id, message: t("{step}: 공격 절차를 적으세요", { step: label }) });
    if (!(step.observation ?? "").trim()) out.push({ code: "no-observation", level: "warning", stepId: step.id, message: t("{step}: 공격 단계 판정 기준을 적으세요", { step: label }) });
    previous = role;
  });
  return out.sort((a, b) => Number(b.level === "error") - Number(a.level === "error"));
}

/** A scenario can be published only when every step has what the catalogue asks of it: a technique, a procedure and a verdict criterion. */
export const publishable = (steps: FlowStep[]): boolean => steps.length > 0 && steps.every((step) => step.technique_id && (step.description ?? "").trim() && (step.observation ?? "").trim());
