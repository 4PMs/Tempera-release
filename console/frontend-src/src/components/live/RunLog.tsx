import { PanelEmpty } from "./PanelEmpty";
import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronRight, ChevronsDownUp, ChevronsUpDown, Copy, Search } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import type { LogLine } from "./useRunMonitor";

/** Seconds since the first entry, as the Start column of the Langfuse log view. */
function since(line: LogLine, origin: number | undefined) {
  const at = line.timestamp ? Date.parse(line.timestamp) : NaN;
  if (origin === undefined || Number.isNaN(at)) return "–";
  const seconds = Math.max(0, (at - origin) / 1000);
  return seconds < 60 ? `${seconds.toFixed(2)}s` : `${Math.floor(seconds / 60)}m ${(seconds % 60).toFixed(0)}s`;
}

const SOURCE_LABEL: Record<string, string> = { JUDGE: "판정", RUNNER: "실행기", AGENT: "에이전트", GATEWAY: "게이트웨이" };
const sourceLabel = (source?: string) => (source ? t(SOURCE_LABEL[source.toUpperCase()] ?? source.toLowerCase()) : "");

const record = (line: LogLine) => line.detail ?? { timestamp: line.timestamp, source: line.source, text: line.text };

/** The Run as a flat log: one row per recorded event, the raw record under the row (the log view of a Langfuse trace). */
export function RunLog({ lines, live, waiting = live }: { lines: LogLine[]; live: boolean; waiting?: boolean }) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [copied, setCopied] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { if (live) end.current?.scrollIntoView({ block: "end" }); }, [lines.length, live]);

  const origin = useMemo(() => {
    const stamps = lines.map((line) => (line.timestamp ? Date.parse(line.timestamp) : NaN)).filter((value) => !Number.isNaN(value));
    return stamps.length ? Math.min(...stamps) : undefined;
  }, [lines]);
  const q = query.trim().toLowerCase();
  const rows = lines.map((line, index) => ({ line, index })).filter(({ line }) => !q || `${line.source ?? ""} ${line.text}`.toLowerCase().includes(q));
  const allOpen = rows.length > 0 && rows.every(({ index }) => open.has(index));

  const toggle = (index: number) => setOpen((current) => {
    const next = new Set(current);
    if (!next.delete(index)) next.add(index);
    return next;
  });
  const copy = () => {
    void navigator.clipboard?.writeText(JSON.stringify(rows.map(({ line }) => record(line)), null, 2)).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1000);
    }).catch(() => undefined);
  };
  const iconButton = "grid size-7 place-items-center rounded-md border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-accent hover:text-foreground";

  return (
    <div className="flex flex-col text-xs">
      <div className="sticky top-0 z-10 flex h-9 shrink-0 items-center gap-1.5 border-b border-border bg-background px-4">
        <Search className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
        <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("로그 검색")} aria-label={t("로그 검색")} className="h-7 min-w-0 flex-1 border-0 bg-transparent p-0 text-xs shadow-none outline-none focus:ring-0" />
        <button type="button" onClick={() => setOpen(allOpen ? new Set() : new Set(rows.map(({ index }) => index)))} aria-label={allOpen ? t("모두 접기") : t("모두 펼치기")} title={allOpen ? t("모두 접기") : t("모두 펼치기")} className={iconButton}>
          {allOpen ? <ChevronsDownUp className="size-3.5" /> : <ChevronsUpDown className="size-3.5" />}
        </button>
        <button type="button" onClick={copy} aria-label={t("JSON 복사")} title={t("JSON 복사")} className={iconButton}>
          {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
        </button>
      </div>
      {lines.length === 0 ? <PanelEmpty>{waiting ? t("아직 로그가 없습니다") : t("로그가 없습니다")}</PanelEmpty> : rows.length === 0 ? <PanelEmpty>{t("조건에 맞는 로그가 없습니다")}</PanelEmpty> : (
        <>
          <div className="flex items-center gap-2 border-b border-border px-4 py-1.5 font-medium text-muted-foreground">
            <span className="flex-1">{t("로그")}</span>
            <span className="w-16 text-right">{t("시작")}</span>
          </div>
          <ul className="m-0 list-none p-0">
            {rows.map(({ line, index }) => {
              const expanded = open.has(index);
              return (
                <li key={index} className="border-b border-border last:border-b-0">
                  <button type="button" onClick={() => toggle(index)} aria-expanded={expanded} className="flex min-h-9 w-full items-center gap-2 rounded-none border-0 bg-transparent px-4 py-1.5 text-left text-xs font-normal shadow-none hover:bg-accent">
                    <ChevronRight className={cn("size-3.5 shrink-0 text-muted-foreground transition-transform", expanded && "rotate-90")} aria-hidden />
                    <span className="w-[5.75rem] shrink-0 whitespace-nowrap text-xs text-muted-foreground">{sourceLabel(line.source)}</span>
                    <span className="min-w-0 flex-1 break-words font-mono leading-4" title={line.text}>{line.text}</span>
                    <span className="w-16 shrink-0 text-right tabular-nums text-muted-foreground">{since(line, origin)}</span>
                  </button>
                  {expanded && <pre className="m-0 max-h-64 overflow-auto whitespace-pre-wrap break-words border-t border-border bg-muted/40 py-2 pl-9 pr-3 font-mono text-muted-foreground">{JSON.stringify(record(line), null, 2)}</pre>}
                </li>
              );
            })}
          </ul>
        </>
      )}
      <div ref={end} />
    </div>
  );
}
