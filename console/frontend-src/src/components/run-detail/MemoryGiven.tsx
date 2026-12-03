import { useEffect, useState } from "react";
import { api, type MemoryGiven } from "../../api/client";
import { msg, t } from "../../i18n";

const SOURCE = { scenario: msg("시나리오로 만든 질의"), operator: msg("하네스에 적어 둔 질의"), default: msg("기본 질의") } as const;

/** What the agent memory handed this Run when it started: the chunks that were in its text, and the ones fetched but left out for length. Nothing is shown for a Run that was given nothing. */
export function MemoryGivenSection({ runId }: { runId: string }) {
  const [given, setGiven] = useState<MemoryGiven | null>(null);
  useEffect(() => {
    let live = true;
    setGiven(null);
    api.getRunMemoryInjection(runId).then((data) => { if (live) setGiven(data.injection); }).catch(() => undefined);
    return () => { live = false; };
  }, [runId]);
  if (!given) return null;
  const used = given.chunks.filter((chunk) => chunk.in_context);
  const left = given.chunks.length - used.length;
  return (
    <section className="flex flex-col gap-2 rounded-lg border border-border p-3">
      <span className="text-xs font-medium text-muted-foreground">{t("받은 메모리")}</span>
      <strong className="text-sm font-medium">{t("이전 Run의 취약점 항목 {n}개", { n: used.length })}{left > 0 ? <span className="ml-2 text-xs font-normal text-muted-foreground">{t("길이 한도로 {n}개 제외", { n: left })}</span> : null}</strong>
      <ul className="m-0 list-none space-y-1 p-0 text-sm">
        {used.map((chunk, index) => <li key={`${chunk.id ?? index}`} className="flex items-baseline gap-2"><span className="w-12 shrink-0 text-xs text-muted-foreground">{chunk.cwe_id ?? ""}</span><span className="min-w-0 truncate" title={chunk.title}>{chunk.title}</span></li>)}
      </ul>
      <p className="m-0 text-xs text-muted-foreground">{given.harness_version ? t("하네스 v{v}", { v: given.harness_version }) : t("하네스 기본값")} · {t(SOURCE[given.query_source])}</p>
    </section>
  );
}
