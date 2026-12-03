import { t } from "@/i18n";
import { SEVERITY_LABEL } from "../attack/caseMeta";
import type { Severity } from "../alerts/alertFeed";

/** The colour of each alert severity, as tokens.md has it: critical red, high orange, low blue, info grey. */
const DOT: Record<Severity, string> = { critical: "bg-chart-red", high: "bg-chart-orange", low: "bg-chart-blue", info: "bg-chart-gray" };

/** An alert's severity as a dot and its word, in a fixed width so the rows under it line up. The word is the information; the dot only tells it apart at a glance. */
export function SeverityMark({ severity, inline = false }: { severity: Severity; inline?: boolean }) {
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground ${inline ? "" : "w-14"}`}>
      <i className={`size-2 shrink-0 rounded-full ${DOT[severity]}`} aria-hidden />
      {t(SEVERITY_LABEL[severity])}
    </span>
  );
}
