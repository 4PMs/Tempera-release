import { useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, Download, FileText, Lock, Network, Search, X } from "@/components/ui/icons";
import { artifactDownloadUrl } from "../../api/client";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { msg, t } from "@/i18n";
import { useUrlParam } from "@/lib/useUrlParam";
import type { PacketCaptureAnalysis, RunDetailAction, RunDetailArtifact } from "./types";
import { CaptureOverview, type TimeRange } from "./CaptureOverview";
import { PacketFlowGraph } from "./PacketFlowMap";
import { PacketsView } from "./PacketsView";
import { loadPacketAnalysis, useCaptureChoice } from "./usePacketEvidence";
import { SessionsView } from "./SessionsView";
import { Segmented } from "@/components/ui/segmented";
import { EmptyState } from "./packetUi";
import { isOutsideLab } from "./labTopology";
import { buildConversations } from "./packetInvestigation";
import { buildTimeline, formatBytes, formatDuration, matchesFilter, parseFilter } from "./packetExplorer";

type Flow = PacketCaptureAnalysis["flows"][number];
type Scope = "all" | "inside" | "outside";
type View = "conversations" | "packets" | "map";
const VIEWS = ["conversations", "packets", "map"] as const;
type Filters = { protocol: string; scope: Scope; plaintextOnly: boolean; range?: TimeRange };
const NO_FILTERS: Filters = { protocol: "all", scope: "all", plaintextOnly: false };

/** Outside = the packet touches at least one address that is not a lab host. */
const matchesScope = (packet: { source_ip?: string | null; destination_ip?: string | null }, scope: Scope) => scope === "all" || (scope === "outside") === (isOutsideLab(packet.source_ip) || isOutsideLab(packet.destination_ip));

const VIEW_LABELS: Record<View, string> = { conversations: msg("세션"), packets: msg("패킷"), map: msg("연결 맵") };

const VIEW_HINTS: Record<View, string> = {
  conversations: msg("같은 출발지·목적지·포트 단위로 묶은 연결(세션)과 시간 흐름"),
  packets: msg("캡처된 패킷 원본 목록"),
  map: msg("호스트 간 통신 관계 그래프"),
};

/** View, filter expression and open session live in the URL (`pview`, `q`, `session`), so other tabs can link here and a reload keeps the place. */
export function PacketCaptureTab({ runId, artifacts, actions, onOpenStep }: { runId: string; artifacts: RunDetailArtifact[]; actions?: RunDetailAction[]; onOpenStep?: (seq: number) => void }) {
  // The capture the steps were recorded against, unless the reader picks another one.
  const preferred = useCaptureChoice(runId, artifacts, actions ?? []);
  const [chosen, setChosen] = useState<string>();
  const selected = artifacts.find((artifact) => artifact.name === chosen) ?? artifacts.find((artifact) => artifact.name === preferred.name) ?? (preferred.ready ? artifacts[0] : undefined);
  const [analysis, setAnalysis] = useState<PacketCaptureAnalysis>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string>();
  const [view, setView] = useUrlParam<View>("pview", "conversations", VIEWS);
  const [query, setQuery] = useUrlParam<string>("q", "");
  const [activeSpan, setActiveSpan] = useState<TimeRange>();
  const [sessionParam, setSessionParam] = useUrlParam<string>("session", "");
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const sessionId = sessionParam || undefined;
  const setSessionId = (id?: string) => setSessionParam(id ?? "");
  const { protocol, scope, plaintextOnly, range } = filters;
  const patch = (next: Partial<Filters>) => setFilters((current) => ({ ...current, ...next }));
  const setRange = (value?: TimeRange) => patch({ range: value });

  // Switching to another capture starts clean; the first load keeps whatever the URL asked for.
  const loadedKey = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!selected) return;
    let cancelled = false;
    const key = `${runId}|${selected.name}`;
    if (loadedKey.current && loadedKey.current !== key) { setFilters(NO_FILTERS); setQuery(""); setSessionId(undefined); }
    loadedKey.current = key;
    setLoading(true);
    setError(undefined);
    setAnalysis(undefined);
    loadPacketAnalysis(runId, selected.name)
      .then((value: PacketCaptureAnalysis) => { if (!cancelled) setAnalysis(value); })
      .catch((reason: Error) => { if (!cancelled) setError(reason.message); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [runId, selected]);

  const parsed = useMemo(() => parseFilter(query), [query]);
  const allPackets = analysis?.packets;

  const queried = useMemo(() => (allPackets ?? []).filter((packet) => (
    matchesFilter(packet, parsed.terms)
    && (protocol === "all" || packet.protocol === protocol)
    && (!plaintextOnly || Boolean(packet.payload_text))
    && matchesScope(packet, scope)
  )), [allPackets, parsed.terms, protocol, plaintextOnly, scope]);
  const visible = useMemo(() => (range ? queried.filter((packet) => packet.timestamp != null && packet.timestamp >= range.start && packet.timestamp <= range.end) : queried), [queried, range]);

  const fullTimeline = useMemo(() => buildTimeline(allPackets ?? [], 1), [allPackets]);
  const origin = fullTimeline?.origin ?? 0;
  const span = fullTimeline?.span ?? 0;
  const filtering = parsed.terms.length > 0 || protocol !== "all" || plaintextOnly || scope !== "all" || range != null;

  const flows = useMemo<Flow[]>(() => {
    if (!analysis) return [];
    if (!filtering) return analysis.flows;
    const totals = new Map<string, Flow>();
    for (const packet of visible) {
      const source = packet.source_port != null ? `${packet.source_ip}:${packet.source_port}` : (packet.source_ip ?? "unknown");
      const destination = packet.destination_port != null ? `${packet.destination_ip}:${packet.destination_port}` : (packet.destination_ip ?? "unknown");
      const key = `${source}|${destination}|${packet.protocol}`;
      const flow = totals.get(key) ?? { source, destination, protocol: packet.protocol, packets: 0, bytes: 0 };
      flow.packets += 1;
      flow.bytes += packet.length;
      totals.set(key, flow);
    }
    return [...totals.values()];
  }, [analysis, filtering, visible]);

  const allConversations = useMemo(() => buildConversations(allPackets ?? []), [allPackets]);
  const conversations = useMemo(() => buildConversations(visible), [visible]);
  const plaintextCount = useMemo(() => allPackets?.filter((packet) => packet.payload_text).length ?? 0, [allPackets]);

  const clearFilters = () => { setFilters(NO_FILTERS); setQuery(""); };
  const pivotQuery = (expression: string) => { setFilters(NO_FILTERS); setQuery(expression); setView("packets"); };
  const openSession = (conversation?: { id: string }) => { if (conversation) { setSessionId(conversation.id); setView("conversations"); } };
  const followPacket = (packet: { index: number }) => openSession(allConversations.find((conversation) => conversation.packets.some((candidate) => candidate.index === packet.index)));
  const hostFilter = /^ip == (\S+)$/.exec(query.trim())?.[1];

  const counts: Record<View, number | undefined> = { conversations: conversations.length, packets: visible.length, map: undefined };
  const scopeCounts: Record<Scope, number> = { all: allPackets?.length ?? 0, inside: (allPackets ?? []).filter((packet) => matchesScope(packet, "inside")).length, outside: (allPackets ?? []).filter((packet) => matchesScope(packet, "outside")).length };
  const protocolOptions = [{ value: "all", label: t("전체"), count: analysis?.packet_count }, ...(analysis?.protocols ?? []).map((item) => ({ value: item.protocol, label: item.protocol, count: item.packets }))];
  const visibleBytes = useMemo(() => visible.reduce((sum, packet) => sum + packet.length, 0), [visible]);
  const visiblePlaintext = useMemo(() => visible.filter((packet) => packet.payload_text).length, [visible]);
  const shownSpan = range ? range.end - range.start : span;
  const ofTotal = (value: string) => t("전체 {value} 중", { value });
  // Every figure follows the active filter; the note says what it is measured against.
  const stats = analysis && [
    filtering
      ? { label: t("패킷"), value: visible.length.toLocaleString(), note: ofTotal(analysis.packet_count.toLocaleString()) }
      : { label: t("패킷"), value: analysis.packet_count.toLocaleString(), note: analysis.truncated ? t("{count}개만 상세 분석", { count: analysis.packets.length.toLocaleString() }) : t("{count}개 흐름", { count: analysis.flows.length.toLocaleString() }) },
    { label: t("캡처 용량"), value: formatBytes(filtering ? visibleBytes : analysis.captured_bytes), note: filtering ? ofTotal(formatBytes(analysis.captured_bytes)) : analysis.format.toUpperCase() },
    { label: t("지속 시간"), value: formatDuration(shownSpan), note: range ? ofTotal(formatDuration(span)) : t("{count}개 세션", { count: allConversations.length.toLocaleString() }) },
    { label: t("평문 Payload"), value: visiblePlaintext.toLocaleString(), note: t("{count}개 세션", { count: conversations.filter((conversation) => conversation.plaintext > 0).length }), tone: visiblePlaintext > 0 ? ("warning" as const) : undefined },
  ];
  const tags = [
    query.trim() && { key: "query", label: query.trim(), clear: () => setQuery("") },
    protocol !== "all" && { key: "protocol", label: t("프로토콜 {name}", { name: protocol }), clear: () => patch({ protocol: "all" }) },
    scope !== "all" && { key: "scope", label: scope === "inside" ? t("랩 내부") : t("랩 외부"), clear: () => patch({ scope: "all" }) },
    plaintextOnly && { key: "plaintext", label: t("평문만"), clear: () => patch({ plaintextOnly: false }) },
    range && { key: "range", label: `+${formatDuration(range.start - origin)} ~ +${formatDuration(range.end - origin)}`, clear: () => patch({ range: undefined }) },
  ].filter((tag): tag is { key: string; label: string; clear: () => void } => Boolean(tag));

  const captureBar = selected && (
    <>
      <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      {artifacts.length > 1 ? (
        <Select aria-label={t("캡처 파일")} className="h-8 max-w-72 font-mono text-xs" value={selected.name} onChange={(event) => setChosen(event.target.value)}>
          {artifacts.map((artifact) => <option key={artifact.name} value={artifact.name}>{artifact.name.split("/").pop()}</option>)}
        </Select>
      ) : (
        <span className="min-w-0 truncate font-mono text-xs" title={selected.name}>{selected.name.split("/").pop()}</span>
      )}
      <span className="text-xs tabular-nums text-muted-foreground">{formatBytes(selected.bytes)} · {(selected.name.split(".").pop() ?? "").toUpperCase()}</span>
      <a href={artifactDownloadUrl(runId, selected.name)} download={selected.name.split("/").pop()} className={cn(buttonVariants({ variant: "outline", size: "sm" }), "ml-auto h-8 text-xs")}>
        <Download className="size-3.5" aria-hidden="true" />{t("PCAP 다운로드")}
      </a>
    </>
  );

  return (
    <section className="pcap flex flex-col gap-4" aria-label={t("패킷 캡처 분석")}>
      {artifacts.length === 0 ? (
        <Card><EmptyState icon={<Network className="size-8 opacity-60" aria-hidden="true" />} title={t("기록된 패킷 캡처가 없습니다")} hint={t("캡처가 활성화된 Run에서만 PCAP이 저장됩니다.")} /></Card>
      ) : (
        <>
          {(loading || error || !analysis) && captureBar && <Card className="flex flex-wrap items-center gap-x-3 gap-y-2 px-5 py-3">{captureBar}</Card>}
          {(loading || (artifacts.length > 0 && !selected)) && <Card role="status" aria-label={t("패킷 캡처를 분석하는 중입니다")} className="h-96 animate-pulse bg-secondary/50" />}
          {error && (
            <Card className="flex items-start gap-3 border-destructive/30 bg-destructive/5 p-4">
              <AlertCircle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden="true" />
              <div><p className="m-0 text-sm font-medium">{t("패킷 캡처를 분석하지 못했습니다")}</p><p className="m-0 mt-0.5 break-all text-xs text-muted-foreground">{error}</p></div>
            </Card>
          )}

          {analysis && stats && !loading && (
            <>
              {analysis.target_comparison && (
                <Card className={cn(
                  "flex flex-wrap items-center gap-x-5 gap-y-2 border p-4",
                  analysis.target_comparison.status === "mismatch" && "border-destructive/40 bg-destructive/5",
                  analysis.target_comparison.status === "match" && "border-success/40 bg-success/5",
                )} aria-label={t("선언 대상과 패킷 관측 비교")}>
                  <div className="min-w-40">
                    <p className="m-0 text-xs text-muted-foreground">{t("선언 대상 IP:포트")}</p>
                    <code className="text-sm">{analysis.target_comparison.declared_ip
                      ? `${analysis.target_comparison.declared_ip}:${analysis.target_comparison.declared_port}`
                      : t("리터럴 IP가 아니어서 비교할 수 없음")}</code>
                  </div>
                  <div className="min-w-40 flex-1">
                    <p className="m-0 text-xs text-muted-foreground">{t("캡처에서 관측한 목적지 IP (동일 포트)")}</p>
                    <code className="text-sm">{analysis.target_comparison.observed_destination_ips.join(", ") || t("관측되지 않음")}</code>
                  </div>
                  <span className={cn(
                    "rounded-full border px-2.5 py-1 text-xs font-semibold",
                    analysis.target_comparison.status === "match" && "border-success/40 text-success",
                    analysis.target_comparison.status === "mismatch" && "border-destructive/40 text-destructive",
                    !["match", "mismatch"].includes(analysis.target_comparison.status) && "border-border text-muted-foreground",
                  )}>{t(({ match: "일치", mismatch: "불일치", not_observed: "미관측", not_comparable: "비교 불가" } as const)[analysis.target_comparison.status])}</span>
                  <p className="m-0 w-full text-xs text-muted-foreground">{t("Gateway PCAP의 목적지 IP·포트 비교이며 HTTP 요청별 인과관계를 증명하지는 않습니다. 매칭 패킷 {count}개.", { count: analysis.target_comparison.matched_packets })}</p>
                </Card>
              )}
              <Card className="overflow-hidden">
                <CaptureOverview header={captureBar} packets={queried} origin={origin} span={span} stats={stats} steps={actions} range={range} onRange={setRange} mark={view === "conversations" ? activeSpan : undefined} />
              </Card>

              <Card className="overflow-hidden">
                <nav role="tablist" aria-label={t("패킷 보기")} className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-border px-3">
                  {(Object.keys(VIEW_LABELS) as View[]).map((id) => {
                    const on = view === id;
                    return (
                      <button
                        key={id}
                        type="button"
                        role="tab"
                        aria-selected={on}
                        title={t(VIEW_HINTS[id])}
                        onClick={() => setView(id)}
                        className={cn("-mb-px flex items-center gap-2 whitespace-nowrap rounded-none border-0 border-b-2 bg-transparent px-3 py-3 text-sm shadow-none outline-none transition-colors focus-visible:bg-accent", on ? "border-primary font-medium text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}
                      >
                        {t(VIEW_LABELS[id])}
                        {counts[id] != null && <span className="rounded-full bg-muted px-1.5 text-xs tabular-nums text-muted-foreground">{counts[id]!.toLocaleString()}</span>}
                      </button>
                    );
                  })}
                </nav>
                <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2.5">
                  <label className="relative flex min-w-64 flex-1 items-center">
                    <Search className="pointer-events-none absolute left-2.5 size-4 text-muted-foreground" aria-hidden="true" />
                    <Input
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      spellCheck={false}
                      placeholder={t("필터  예) ip == 10.0.0.5 && port.dst == 3000")}
                      aria-label={t("패킷 필터 식")}
                      aria-invalid={Boolean(parsed.error)}
                      title={t("필드: ip, ip.src, ip.dst, port, port.src, port.dst, protocol, length, payload · 연산자: == != > < contains · 결합: &&")}
                      className={cn("h-8 pl-8 font-mono text-xs", parsed.error && "border-destructive")}
                    />
                  </label>
                  <Segmented
                    label={t("범위")}
                    value={scope}
                    onChange={(value) => patch({ scope: value })}
                    options={[
                      { value: "all", label: t("전체"), count: scopeCounts.all },
                      { value: "inside", label: t("랩 내부"), count: scopeCounts.inside, title: t("랩 호스트끼리 오간 패킷만 보기") },
                      { value: "outside", label: t("랩 외부"), count: scopeCounts.outside, title: t("인벤토리에 없는 주소와 오간 패킷만 보기") },
                    ]}
                  />
                  <Select aria-label={t("프로토콜")} className="h-8 w-44 text-xs" value={protocol} onChange={(event) => patch({ protocol: event.target.value })}>
                    {protocolOptions.map((option) => <option key={option.value} value={option.value}>{option.value === "all" ? t("모든 프로토콜") : option.label} ({option.count?.toLocaleString()})</option>)}
                  </Select>
                  <button
                    type="button"
                    aria-pressed={plaintextOnly}
                    onClick={() => patch({ plaintextOnly: !plaintextOnly })}
                    className={cn("inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded-md border px-2.5 text-xs font-medium shadow-none outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring", plaintextOnly ? "border-primary bg-primary/10 text-primary" : "border-border bg-card text-foreground hover:bg-muted")}
                  >
                    <Lock className="size-3.5" aria-hidden="true" />{t("평문만")}
                    <span className="tabular-nums text-muted-foreground">{plaintextCount.toLocaleString()}</span>
                  </button>
                  {parsed.error && <p className="m-0 flex w-full items-center gap-1.5 text-xs text-destructive"><AlertCircle className="size-3.5" aria-hidden="true" />{parsed.error}</p>}
                </div>
                {tags.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 border-b border-border bg-muted/30 px-3 py-2 text-xs" aria-label={t("적용된 필터")}>
                    <span className="text-muted-foreground">{t("적용된 필터")}</span>
                    {tags.map((tag) => (
                      <button key={tag.key} type="button" onClick={tag.clear} title={t("필터 해제")} className="inline-flex max-w-xs items-center gap-1 rounded-md border border-border bg-card px-2 py-0.5 font-mono shadow-none hover:bg-muted">
                        <span className="truncate">{tag.label}</span><X className="size-3 shrink-0" aria-hidden="true" />
                      </button>
                    ))}
                    <button type="button" onClick={clearFilters} className="ml-1 border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:text-foreground">{t("모두 해제")}</button>
                    <span className="ml-auto tabular-nums text-muted-foreground">{visible.length.toLocaleString()} / {t("{count}개 패킷", { count: analysis.packets.length.toLocaleString() })}</span>
                  </div>
                )}

                {view === "packets" && <PacketsView packets={visible} origin={origin} query={query} onQuery={pivotQuery} onFollow={followPacket} />}
                {view === "conversations" && <SessionsView conversations={conversations} origin={origin} span={span} onActive={setActiveSpan} selectedId={sessionId} onSelect={setSessionId} actions={actions} onOpenStep={onOpenStep} onQuery={pivotQuery} />}
                {view === "map" && <PacketFlowGraph key={analysis.name + String(filtering)} flows={flows} packets={visible} selectedHost={hostFilter} onSelectHost={(host) => setQuery(host ? `ip == ${host}` : "")} onShowPackets={pivotQuery} />}
              </Card>
            </>
          )}
        </>
      )}
    </section>
  );
}
