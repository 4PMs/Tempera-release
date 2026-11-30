import { useEffect, useState } from "react";
import { Brain, ChevronRight } from "@/components/ui/icons";
import { t } from "@/i18n";
import { api } from "../../api/client";

/** Shows the environment's indexed findings; retrieval determines the injected subset. */
export function MemoryPreview({ environmentName }: { environmentName: string }) {
  const [count, setCount] = useState<number | null>(null);
  useEffect(() => {
    if (!environmentName) return;
    let cancelled = false;
    api.getMemoryStats().then((stats: { environments: { environment: string; total_findings: number }[] }) => {
      if (cancelled) return;
      const env = stats.environments.find((e) => e.environment === environmentName);
      setCount(env?.total_findings ?? 0);
    }).catch(() => undefined);
    return () => { cancelled = true; };
  }, [environmentName]);

  if (count == null || count === 0) return null;
  return (
    <div className="flex items-center gap-2 rounded-lg border border-border px-3 py-2">
      <Brain className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
      <span className="text-xs text-muted-foreground">
        {t("취약점 항목 {n}개", { n: count })}
      </span>
      <ChevronRight className="ml-auto size-3 shrink-0 text-muted-foreground/50" aria-hidden />
      <span className="text-xs text-muted-foreground">{t("인덱스")}</span>
    </div>
  );
}
