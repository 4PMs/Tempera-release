import { t } from "@/i18n";
import { useEffect, useState } from "react";
import { cn } from "@/lib/utils";
import type { RunDetailArtifact } from "./types";

export function EvidenceTab({ runId, artifacts }: { runId: string; artifacts: RunDetailArtifact[] }) {
  const [selected, setSelected] = useState(artifacts[0]);
  useEffect(() => {
    setSelected((current) => (current && artifacts.some((artifact) => artifact.name === current.name) ? current : artifacts[0]));
  }, [artifacts]);
  return (
    <section className="surface" aria-label={t("증거 파일")}>
      <div className="flex items-start justify-between gap-3 border-b border-border p-4">
        <div>
          <h2 className="m-0 text-sm font-semibold">{t("증거 파일")}</h2>
          <p className="m-0 mt-0.5 text-xs text-muted-foreground">{t("Run 결과와 정책 판정을 뒷받침하는 원본 아티팩트입니다.")}</p>
        </div>
        <span className="text-xs text-muted-foreground">{t("{n}개", { n: artifacts.length })}</span>
      </div>
      {artifacts.length === 0 ? (
        <p className="m-0 px-4 py-12 text-center text-sm text-muted-foreground">{t("이 Run에 기록된 증거 파일이 없습니다.")}</p>
      ) : (
        <div className="grid min-h-80 md:grid-cols-[16rem_minmax(0,1fr)]">
          <ul className="m-0 max-h-[32rem] list-none overflow-y-auto border-b border-border p-2 md:border-b-0 md:border-r">
            {artifacts.map((artifact) => (
              <li key={artifact.name}>
                <button
                  type="button"
                  onClick={() => setSelected(artifact)}
                  aria-current={selected?.name === artifact.name}
                  className={cn(
                    "w-full rounded-md border-0 bg-transparent px-3 py-2 text-left shadow-none transition-colors hover:bg-accent/60",
                    selected?.name === artifact.name && "bg-accent",
                  )}
                >
                  <span className="block truncate font-mono text-xs" title={artifact.name}>{artifact.name}</span>
                  <span className="block text-xs text-muted-foreground">{t("{n}자", { n: (artifact.content?.length ?? 0).toLocaleString() })}</span>
                </button>
              </li>
            ))}
          </ul>
          {selected && (
            <div className="min-w-0 p-3" id={`artifact-${selected.name}`}>
              <div className="mb-2 flex items-baseline gap-2 text-xs text-muted-foreground">
                <b className="font-mono text-foreground">{selected.name}</b>
                <span>{t("Run {id} · 원본 데이터", { id: runId })}</span>
              </div>
              <pre className="m-0 max-h-[30rem] overflow-auto rounded-md border border-border bg-secondary/50 p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap break-all">{selected.content ?? ""}</pre>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
