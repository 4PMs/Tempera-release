import { useEffect, useMemo, useState } from "react";
import { Check, Copy, FileLock2 } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Segmented } from "@/components/ui/segmented";
import { Time } from "@/components/ui/time";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "../../api/client";
import type { StepRow } from "../analysis/analysisModel";
import { EvidenceFiles } from "./EvidenceFiles";
import { PacketCapture } from "./PacketCapture";
import type { RunDetailArtifact } from "../run-detail/types";
import type { PageRun } from "../run-history/types";
import { ObservedLog } from "./ObservedLog";

type Source = "records" | "packets" | "files";
type Sealed = { schema?: string; sealed_at?: string; sha256?: string; sources?: Record<string, unknown>; source?: string | null; observed_at?: string | null; references?: unknown[]; independent_verification?: unknown };

/** The hash of what the Run sealed, shortened, copyable: what the reader can check a download against. */
function Seal({ sealed }: { sealed: Sealed }) {
  const [done, setDone] = useState(false);
  if (!sealed.sha256 && !sealed.sealed_at) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border border-border bg-card px-4 py-2.5 text-sm">
      <span className="flex items-center gap-1.5 font-medium"><FileLock2 className="size-4 text-muted-foreground" aria-hidden />{t("봉인된 증거")}</span>
      {sealed.sealed_at && <span className="text-muted-foreground"><Time value={sealed.sealed_at} /></span>}
      {sealed.sha256 && (
        <button type="button" title={sealed.sha256} onClick={() => { void navigator.clipboard?.writeText(sealed.sha256 as string); setDone(true); window.setTimeout(() => setDone(false), 1500); }} className="inline-flex items-center gap-1.5 border-0 bg-transparent p-0 font-mono text-xs text-muted-foreground shadow-none hover:text-foreground">
          SHA-256 {sealed.sha256.slice(0, 16)}…{done ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
        </button>
      )}
      {(sealed.sources || sealed.source) && <span className="ml-auto text-xs text-muted-foreground">{sealed.source ?? Object.keys(sealed.sources ?? {}).join(" · ")}</span>}
      {sealed.references && <span className="text-xs text-muted-foreground">{t("증적 참조")}: {sealed.references.length}</span>}
      {sealed.independent_verification === true && <span className="text-xs text-muted-foreground">{t("독립 검증")}</span>}
    </div>
  );
}

/**
 * Evidence: what stands behind the Run's result. The seal (when it was closed and its hash), then the three kinds of proof one at a time: the
 * records the gateway made of each request, the packet capture of the network (Arkime's sessions and packets), and the files themselves to
 * download. A step chosen in another tab is the record open here.
 */
export function EvidenceTab({ run, rows, artifacts, loading, selected, onSelect, onOpenStep }: { run: PageRun; rows: StepRow[]; artifacts: RunDetailArtifact[]; loading: boolean; selected?: number; onSelect: (seq: number) => void; onOpenStep: (seq: number) => void }) {
  const [sealed, setSealed] = useState<Sealed | undefined>();
  const [links, setLinks] = useState<Sealed | undefined>();
  const [source, setSource] = useState<Source>("records");
  useEffect(() => {
    let stale = false;
    setSealed(undefined); setLinks(undefined); setSource("records");
    api.getEvidence(run.run_id).then((next: Sealed) => { if (!stale) setSealed(next); }).catch(() => undefined);
    api.getEvidenceLinks(run.run_id).then((next) => { if (!stale) setLinks(next); }).catch(() => undefined);
    return () => { stale = true; };
  }, [run.run_id]);
  const pcaps = useMemo(() => (artifacts ?? []).filter((artifact) => artifact.type === "pcap"), [artifacts]);
  const options = [
    { value: "records" as const, label: t("관측 기록"), count: rows.filter((row) => row.kind !== "done").length },
    { value: "packets" as const, label: t("패킷 캡처"), count: pcaps.length },
    { value: "files" as const, label: t("파일"), count: artifacts?.length ?? 0 },
  ];
  return (
    <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-3 p-4 md:p-6">
      <Segmented label={t("증거 종류")} value={source} onChange={setSource} options={options} className="self-start" />
      {(sealed || links) && <Seal sealed={{ ...sealed, ...links }} />}
      {source === "records" && (loading ? <Skeleton className="h-40 w-full" /> : <ObservedLog rows={rows} selected={selected} onSelect={onSelect} onOpenStep={onOpenStep} />)}
      {source === "packets" && (pcaps.length === 0 ? <p className="m-0 p-6 text-sm text-muted-foreground">{t("이 Run에는 패킷 캡처가 없습니다.")}</p> : <PacketCapture runId={run.run_id} artifacts={pcaps} rows={rows} onOpenStep={onOpenStep} />)}
      {source === "files" && <EvidenceFiles runId={run.run_id} artifacts={artifacts ?? []} />}
    </div>
  );
}
