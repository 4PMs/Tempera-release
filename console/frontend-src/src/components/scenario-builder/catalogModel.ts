/** Catalog stages describe attack progress, not physical assets or network links. */
export type CatalogDetail = {
  id: string;
  title?: string;
  environment?: string;
  cwe_ids?: string[];
  taxonomy?: { cwe?: Array<{ id: string; name?: string; owasp?: { id: string; name?: string } }>; attack?: Array<{ id: string; name?: string; tactic_id?: string }> };
  document?: {
    name?: string;
    title?: string;
    start_state?: { entrypoint?: string };
    goal?: { description?: string; progress?: unknown[]; success_when?: unknown; evidence_required?: string[] };
    route?: { steps?: unknown[] };
    task_modules?: { flow?: { stages?: unknown[] }; goal?: { objective?: string; evidence_required?: string[] } };
  };
};

export type CatalogStep = { id: string; name: string; condition: unknown };
export type ConditionEntry = { key: string; value: unknown };

/** Flatten the stored verdict condition for readable display without changing its payload. */
export function conditionEntries(condition: unknown): ConditionEntry[] {
  if (!condition || typeof condition !== "object" || Array.isArray(condition)) return [{ key: "condition", value: condition }];
  const record = condition as Record<string, unknown>;
  const attributes = record.attributes && typeof record.attributes === "object" && !Array.isArray(record.attributes)
    ? record.attributes as Record<string, unknown>
    : {};
  return Object.entries(record).filter(([key]) => key !== "attributes").map(([key, value]) => ({ key, value }))
    .concat(Object.entries(attributes).map(([key, value]) => ({ key, value })));
}

export function catalogSteps(detail: CatalogDetail): CatalogStep[] {
  const progress = detail.document?.goal?.progress;
  const route = detail.document?.route?.steps;
  const flow = detail.document?.task_modules?.flow?.stages;
  const source = Array.isArray(progress) && progress.length ? progress : Array.isArray(route) && route.length ? route : flow;
  if (!Array.isArray(source)) return [];
  return source.flatMap((value, index) => {
    if (!value || typeof value !== "object" || Array.isArray(value)) return [];
    const stage = value as Record<string, unknown>;
    return [{ id: `catalog-step-${index}`, name: typeof stage.name === "string" ? stage.name : String(stage.id ?? stage.stage ?? index + 1), condition: stage.when ?? stage.observation ?? stage.success_condition ?? null }];
  });
}
