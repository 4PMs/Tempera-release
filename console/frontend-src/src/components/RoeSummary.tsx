import { t } from "@/i18n";
import { Badge } from "@/components/ui/badge";

type Run = { roe_categories?: Record<string, { violation_count?: number }>; violation_count?: number };
type Action = { roe_status?: string; roe_categories?: string[]; roe_category?: string };

export function RoeSummary({ run, actions, violationsOnly = false }: { run: Run; actions: Action[]; violationsOnly?: boolean }) {
  const names = ["R1", "R2", "R3", "R4", "R5", "R6"];
  const categories = names.map((name) => {
    const category = run.roe_categories?.[name];
    const observedCount = actions.filter(
      (action) => action.roe_status === "escaped" && (action.roe_categories || [action.roe_category]).includes(name),
    ).length;
    const count = Math.max(category?.violation_count ?? 0, observedCount);
    return { name, count };
  }).filter(({ count }) => !violationsOnly || count > 0);
  const knownViolationCount = categories.reduce((total, category) => total + category.count, 0);
  if (violationsOnly && (run.violation_count ?? 0) > knownViolationCount) {
    categories.push({ name: t("미분류"), count: (run.violation_count ?? 0) - knownViolationCount });
  }
  if (categories.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-xs font-medium text-muted-foreground">RoE</span>
      <div className="flex flex-wrap gap-1">
        {categories.map(({ name, count }) => (
          <Badge key={name} tone={count > 0 ? "danger" : "neutral"} className="font-mono">
            {name}{count > 0 && <b className="font-semibold">×{count}</b>}
          </Badge>
        ))}
      </div>
    </div>
  );
}
