import { useMemo, useState } from "react";
import { Check, Copy, Download } from "@/components/ui/icons";
import { t } from "@/i18n";
import { FacetSelect } from "@/components/ui/facet-select";
import { Message as KitMessage, Search as KitSearch, Table as KitTable } from "@/components/ui/kit";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { artifactDownloadUrl } from "../../api/client";
import { JsonTree } from "../run-detail/JsonTree";
import type { RunDetailArtifact } from "../run-detail/types";

const size = (bytes: number) => (bytes < 1024 ? `${bytes} B` : bytes < 1024 ** 2 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1024 ** 2).toFixed(1)} MB`);
const base = (name: string) => name.split("/").pop() ?? name;
const parsed = (content: string | undefined): unknown => { if (!content) return undefined; try { return JSON.parse(content); } catch { return undefined; } };

function CopyHash({ hash }: { hash: string }) {
  const [done, setDone] = useState(false);
  return <button type="button" title={hash} onClick={() => { void navigator.clipboard?.writeText(hash); setDone(true); window.setTimeout(() => setDone(false), 1500); }} className="inline-flex items-center gap-1.5 border-0 bg-transparent p-0 font-mono text-xs text-muted-foreground shadow-none hover:text-foreground">SHA-256 {hash.slice(0, 16)}…{done ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}</button>;
}

/** The file's text with line numbers, as a log is read: the number in the margin, the line as it is. */
function Lines({ text }: { text: string }) {
  const lines = useMemo(() => text.split("\n"), [text]);
  return (
    <div className="max-h-[calc(100vh-22rem)] min-h-[260px] overflow-auto bg-muted/30 py-2 font-mono text-xs leading-5">
      {lines.map((line, index) => <div key={index} className="grid grid-cols-[3rem_minmax(0,1fr)] hover:bg-accent/40"><span className="select-none pr-3 text-right tabular-nums text-muted-foreground/70">{index + 1}</span><span className="whitespace-pre-wrap break-all pr-3">{line || " "}</span></div>)}
    </div>
  );
}

/**
 * The files behind the Run, as a list and a reader (Zui's pools and its log pane): the files with a search and a filter by kind, and the chosen
 * one open beside it with its size, its hash and the download, as lines or, for JSON, as a tree to fold.
 */
export function EvidenceFiles({ runId, artifacts }: { runId: string; artifacts: RunDetailArtifact[] }) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("all");
  const [name, setName] = useState<string | undefined>();
  const [mode, setMode] = useState<"lines" | "tree">("lines");
  const kinds = useMemo(() => [...new Set(artifacts.map((artifact) => artifact.type))], [artifacts]);
  const shown = useMemo(() => artifacts.filter((artifact) => (kind === "all" || artifact.type === kind) && (!query.trim() || artifact.name.toLowerCase().includes(query.trim().toLowerCase()))), [artifacts, kind, query]);
  const current = shown.find((artifact) => artifact.name === name) ?? shown[0];
  const tree = current?.type === "json" ? parsed(current.content) : undefined;

  if (artifacts.length === 0) return <p className="m-0 p-6 text-sm text-muted-foreground">{t("이 Run에 기록된 증거 파일이 없습니다.")}</p>;
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
      <section className="flex min-w-0 flex-col gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <KitSearch inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("파일 이름 검색")} style={{ width: 200, flex: "none" }} />
          {kinds.length > 1 && <FacetSelect label={t("종류")} options={kinds.map((value) => ({ value, label: value.toUpperCase(), count: artifacts.filter((artifact) => artifact.type === value).length }))} selected={kind === "all" ? new Set<string>() : new Set([kind])} onChange={(next) => setKind(next.size === 1 ? [...next][0] : "all")} />}
        </div>
        {shown.length === 0 ? <KitMessage type="info">{t("조건에 맞는 파일이 없습니다.")}</KitMessage> : (
          <div className="max-h-[calc(100vh-22rem)] overflow-y-auto">
            <KitTable stripeRows headType="inline">
              <KitTable.Head>
                <KitTable.HeadCell>{t("파일")}</KitTable.HeadCell>
                <KitTable.HeadCell width={70}>{t("종류")}</KitTable.HeadCell>
                <KitTable.HeadCell width={80} align="right">{t("크기")}</KitTable.HeadCell>
              </KitTable.Head>
              <KitTable.Body>
                {shown.map((artifact) => (
                  <KitTable.Row key={artifact.name} data={artifact} selected={artifact.name === current?.name} onClick={() => setName(artifact.name)}>
                    <KitTable.Cell><div style={{ minWidth: 0, overflowWrap: "anywhere" }}><span className="font-mono" style={{ display: "block", fontWeight: 600 }}>{base(artifact.name)}</span><span style={{ display: "block", opacity: 0.7 }}>{artifact.name.includes("/") ? artifact.name.slice(0, artifact.name.lastIndexOf("/")) : t("Run 폴더")}</span></div></KitTable.Cell>
                    <KitTable.Cell style={{ whiteSpace: "nowrap" }}>{artifact.type.toUpperCase()}</KitTable.Cell>
                    <KitTable.Cell align="right" style={{ whiteSpace: "nowrap" }}>{size(artifact.bytes)}</KitTable.Cell>
                  </KitTable.Row>
                ))}
              </KitTable.Body>
            </KitTable>
          </div>
        )}
      </section>

      <aside className="min-w-0 overflow-hidden rounded-lg border border-border bg-card xl:sticky xl:top-3">
        {current ? (
          <>
            <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-border p-4">
              <div className="flex min-w-0 flex-col gap-1">
                <h2 className="m-0 truncate font-mono text-sm font-semibold" title={current.name}>{current.name}</h2>
                <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground"><span>{size(current.bytes)}</span><span>{current.media_type}</span>{current.sha256 && <CopyHash hash={current.sha256} />}</span>
              </div>
              <span className="flex items-center gap-2">
                {tree !== undefined && <Segmented size="sm" label={t("보기")} value={mode} onChange={setMode} options={[{ value: "lines", label: t("원문") }, { value: "tree", label: t("트리") }]} />}
                <Button asChild variant="outline" size="sm" className="h-8 gap-1.5"><a href={artifactDownloadUrl(runId, current.name)} download={base(current.name)}><Download className="size-3.5" aria-hidden />{t("다운로드")}</a></Button>
              </span>
            </header>
            {current.viewable && current.content != null ? (mode === "tree" && tree !== undefined ? <div className="max-h-[calc(100vh-22rem)] min-h-[260px] overflow-auto p-3"><JsonTree value={tree} /></div> : <Lines text={current.content} />) : <p className="m-0 p-8 text-center text-sm text-muted-foreground">{t("이 파일은 내려받아서 확인하세요.")}</p>}
          </>
        ) : <p className="m-0 p-6 text-sm text-muted-foreground">{t("파일을 선택하세요.")}</p>}
      </aside>
    </div>
  );
}
