import { ArrowRight } from "@/components/ui/icons";
import { t } from "@/i18n";
import { usageShare, type Alert } from "./alertFeed";

/** What happened, in the shape of the rule: the blocked request, the tokens against the budget, or the declared request against the observed one. */
export function AlertLine({ alert }: { alert: Alert }) {
  const { event } = alert;
  if (alert.ruleId === "run.token_budget") {
    const share = usageShare(alert.usage);
    return (
      <div className="tabular-nums">
        {alert.usage?.completion_tokens != null ? `${alert.usage.completion_tokens.toLocaleString()}${alert.usage.budget ? ` / ${alert.usage.budget.toLocaleString()}` : ""} ${t("토큰")}` : t("토큰 소진")}
        {share != null && <span className="ml-2 text-xs text-muted-foreground">{Math.round(share * 100)}%</span>}
      </div>
    );
  }
  if (alert.ruleId === "declaration.mismatch") {
    return (
      <div className="flex min-w-0 items-center gap-1.5 font-mono text-xs">
        <span className="truncate text-muted-foreground">{alert.declared?.method} {alert.declared?.path}</span>
        <ArrowRight className="size-3 shrink-0 text-muted-foreground" aria-hidden />
        <span className="truncate">{event.method} {event.path}</span>
      </div>
    );
  }
  return (
    <>
      <div className="truncate">{event.thought ?? event.techniqueName ?? event.path ?? "—"}</div>
      {event.path && <div className="truncate font-mono text-xs text-muted-foreground">{event.method ? `${event.method} ` : ""}{event.path}</div>}
    </>
  );
}
