import { Download, FileJson2 } from "@/components/ui/icons";
import { artifactDownloadUrl } from "../../api/client";
import type { RunDetailArtifact } from "./types";

const formatBytes = (bytes: number) => {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
};

export function ArtifactsTab({ runId, artifacts }: { runId: string; artifacts: RunDetailArtifact[] }) {
  return (
    <section className="overflow-hidden rounded-lg border border-border bg-card" aria-label="Run 아티팩트">
      <div className="flex items-start justify-between gap-3 border-b border-border p-4">
        <div>
          <h2 className="m-0 text-sm font-semibold">Run 아티팩트</h2>
          <p className="m-0 mt-0.5 text-xs text-muted-foreground">Run 결과와 원본 증거 파일을 내려받을 수 있습니다.</p>
        </div>
        <span className="text-xs text-muted-foreground">{artifacts.length}개</span>
      </div>
      {artifacts.length === 0 ? (
        <p className="m-0 px-4 py-12 text-center text-sm text-muted-foreground">이 Run에 기록된 아티팩트가 없습니다.</p>
      ) : (
        <ul className="m-0 list-none divide-y divide-border p-0">
          {artifacts.map((artifact) => {
            return (
              <li key={artifact.name} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex min-w-0 items-start gap-3">
                  <span className="mt-0.5 rounded-lg bg-secondary p-2 text-muted-foreground"><FileJson2 className="size-4" aria-hidden="true" /></span>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <b className="truncate font-mono text-xs" title={artifact.name}>{artifact.name}</b>
                      <span className="rounded-full bg-secondary px-2 py-0.5 text-2xs font-medium uppercase text-muted-foreground">{artifact.type}</span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-2xs text-muted-foreground">
                      <span>{formatBytes(artifact.bytes)}</span>
                      {artifact.sha256 && <span className="max-w-80 truncate font-mono" title={artifact.sha256}>SHA-256 {artifact.sha256}</span>}
                    </div>
                  </div>
                </div>
                <a
                  href={artifactDownloadUrl(runId, artifact.name)}
                  download={artifact.name.split("/").pop()}
                  className="inline-flex shrink-0 items-center justify-center gap-2 rounded-md border border-border bg-background px-3 py-2 text-xs font-medium text-foreground no-underline transition-colors hover:bg-accent"
                >
                  <Download className="size-3.5" aria-hidden="true" />
                  다운로드
                </a>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
