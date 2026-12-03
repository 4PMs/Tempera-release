import { useEffect, useState } from "react";
import { api } from "../../api/client";

/** What each alert rule watches for, by rule id: the basis of its severity, shown on hover in the rule filter. */
export function useRuleConditions(): Record<string, string> {
  const [conditions, setConditions] = useState<Record<string, string>>({});
  useEffect(() => {
    let live = true;
    (api.getAlertRules() as Promise<{ rules?: Array<{ id: string; condition: string }> }>)
      .then((result) => { if (live) setConditions(Object.fromEntries((result.rules ?? []).map((rule) => [rule.id, rule.condition]))); })
      .catch(() => undefined);
    return () => { live = false; };
  }, []);
  return conditions;
}
