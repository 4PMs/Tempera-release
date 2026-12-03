import { Fragment, useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpRight, Copy, Filter, ChevronDown, ChevronRight, Download, Lock, Search, X } from "@/components/ui/icons";
import { Bar, BarChart, ReferenceArea, ReferenceLine, XAxis, YAxis } from "recharts";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { RowContextMenu, copyText } from "@/components/ui/row-context-menu";
import { FacetSelect } from "@/components/ui/facet-select";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ChartContainer, ChartTooltip, type ChartConfig } from "@/components/ui/shadcn/chart";
import { artifactDownloadUrl } from "../../api/client";
import type { StepRow } from "../analysis/analysisModel";
import { isOutsideLab, hostLabel } from "../run-detail/labTopology";
import { buildTimeline, formatBytes, formatDuration, matchesFilter, parseFilter, protocolTone, serviceName, type ProtocolTone } from "../run-detail/packetExplorer";
import { buildConversations, followStream, type Conversation } from "../run-detail/packetInvestigation";
import { buildExchanges, linkStep, toEpoch } from "../run-detail/sessionModel";
import { PacketFlowGraph } from "../run-detail/PacketFlowMap";
import type { PacketCaptureAnalysis, RunDetailArtifact } from "../run-detail/types";
import { loadPacketAnalysis, useCaptureChoice } from "../run-detail/usePacketEvidence";
import { PacketSession } from "./PacketSession";
import { STEP_COLOR } from "./verdictStyle";
import { stepNo } from "../../utils/format";

type Scope = "all" | "inside" | "outside";
type Sort = "start" | "packets" | "bytes" | "duration";
type Range = { start: number; end: number };
type Point = { index: number; label: string } & Record<ProtocolTone, number>;

const TONES: ProtocolTone[] = ["tcp", "udp", "icmp", "other"];
/** The protocols in steps of one grey, the darkest for TCP: the colour of this chart is kept for the steps of the agent that stand out in it. */
const TONE_FILL: Record<ProtocolTone, string> = { tcp: "var(--chart-ink)", udp: "color-mix(in oklab, var(--muted-foreground) 75%, transparent)", icmp: "color-mix(in oklab, var(--muted-foreground) 45%, transparent)", other: "color-mix(in oklab, var(--muted-foreground) 25%, transparent)" };
/** The marks above the chart for the steps that matter, in the shapes of every other view. */
const MARKS = { goal: { label: "목표 도달" }, violation: { label: "교전 규칙 위반" }, blocked: { label: "차단" } } as const;
function MarkShape({ verdict, x, y }: { verdict: "goal" | "violation" | "blocked"; x: number; y: number }) {
  const fill = STEP_COLOR[verdict];
  return verdict === "goal" ? <rect x={x - 4} y={y - 4} width={8} height={8} transform={`rotate(45 ${x} ${y})`} fill={fill} /> : verdict === "violation" ? <polygon points={`${x},${y - 5} ${x + 5},${y + 4} ${x - 5},${y + 4}`} fill={fill} /> : <rect x={x - 4} y={y - 4} width={8} height={8} rx={1} fill={fill} />;
}
const toneOf = (packet: { source_ip?: string | null; destination_ip?: string | null }, scope: Scope) => scope === "all" || (scope === "outside") === (isOutsideLab(packet.source_ip) || isOutsideLab(packet.destination_ip));

/** A host as the lab names it (agent, gateway, target), with its port and, when it is a known service, the service. */
function Endpoint({ address, port }: { address: string; port?: number | null }) {
  const service = serviceName(port);
  const name = hostLabel(address);
  return <span className="flex min-w-0 items-baseline gap-1.5"><span className={cn("truncate", name !== address && "font-medium")} title={address}>{name}</span>{port != null && <span className="shrink-0 font-mono text-xs text-muted-foreground">:{port}{service ? ` ${service}` : ""}</span>}</span>;
}

/** The capture over time, one bar per slice stacked by protocol; the agent's blocked, rule-breaking and goal steps are the lines across it, and a drag over it narrows the sessions to that window. */
function Histogram({ analysis, rows, range, onRange }: { analysis: PacketCaptureAnalysis; rows: StepRow[]; range: Range | null; onRange: (range: Range | null) => void }) {
  const timeline = useMemo(() => buildTimeline(analysis.packets, 60), [analysis]);
  const [drag, setDrag] = useState<{ from: number; to: number } | null>(null);
  if (!timeline) return null;
  const { origin, span, buckets } = timeline;
  const data: Point[] = buckets.map((bucket, index) => ({ index, label: `+${formatDuration(bucket.start - origin)}`, ...(Object.fromEntries(TONES.map((tone) => [tone, Object.entries(bucket.byProtocol).filter(([protocol]) => protocolTone(protocol) === tone).reduce((sum, [, count]) => sum + count, 0)])) as Record<ProtocolTone, number>) }));
  const config = Object.fromEntries(TONES.map((tone) => [tone, { label: tone.toUpperCase(), color: TONE_FILL[tone] }])) satisfies ChartConfig;
  const marks = rows.filter((row) => row.verdict !== "allowed").flatMap((row) => { const at = toEpoch(row.time); return at != null && at >= origin && at <= origin + span ? [{ seq: row.seq, verdict: row.verdict, index: Math.min(buckets.length - 1, Math.floor(((at - origin) / span) * buckets.length)) }] : []; });
  const chosen = range ? { from: buckets.findIndex((bucket) => bucket.start >= range.start - 1e-9), to: buckets.findIndex((bucket) => bucket.end >= range.end - 1e-9) } : null;
  const finish = () => { if (drag) { const lo = Math.min(drag.from, drag.to); const hi = Math.max(drag.from, drag.to); onRange({ start: buckets[lo].start, end: buckets[hi].end }); } setDrag(null); };
  return (
    <ChartContainer config={config} className="h-28 w-full select-none">
      <BarChart data={data} margin={{ top: 16, right: 4, bottom: 0, left: 4 }} barCategoryGap={1}
        onMouseDown={(state) => { const index = Number(state?.activeLabel); if (Number.isFinite(index)) setDrag({ from: index, to: index }); }}
        onMouseMove={(state) => { if (drag) { const index = Number(state?.activeLabel); if (Number.isFinite(index)) setDrag({ ...drag, to: index }); } }}
        onMouseUp={finish}>
        <XAxis dataKey="index" hide />
        <YAxis hide allowDecimals={false} />
        <ChartTooltip cursor={false} content={({ payload }) => {
          const point = payload?.[0]?.payload as Point | undefined;
          return point ? <div className="grid gap-1 rounded-lg border border-border/60 bg-background px-2.5 py-1.5 text-xs shadow-xl"><span className="font-mono text-muted-foreground">{point.label}</span>{TONES.filter((tone) => point[tone] > 0).map((tone) => <span key={tone} className="flex items-center gap-1.5"><i className="size-2 rounded-sm" style={{ background: TONE_FILL[tone] }} />{tone.toUpperCase()}<b className="ml-auto pl-3 tabular-nums">{point[tone]}</b></span>)}</div> : null;
        }} />
        {TONES.map((tone) => <Bar key={tone} dataKey={tone} stackId="packets" fill={`var(--color-${tone})`} radius={0} />)}
        {marks.map((mark) => <ReferenceLine key={mark.seq} x={mark.index} stroke="var(--muted-foreground)" strokeOpacity={0.5} strokeWidth={1} label={{ position: "top", content: (props: { viewBox?: unknown }) => <MarkShape verdict={mark.verdict as "goal" | "violation" | "blocked"} x={(props.viewBox as { x?: number } | undefined)?.x ?? 0} y={6} /> }} />)}
        {drag && <ReferenceArea x1={Math.min(drag.from, drag.to)} x2={Math.max(drag.from, drag.to)} fill="var(--primary)" fillOpacity={0.18} />}
        {!drag && chosen && chosen.from >= 0 && chosen.to >= 0 && <ReferenceArea x1={chosen.from} x2={chosen.to} fill="var(--primary)" fillOpacity={0.18} />}
      </BarChart>
    </ChartContainer>
  );
}

/**
 * Packet capture, laid out as Arkime lays out its sessions: one line for the capture (its size, its length, the download), the capture over
 * time with the agent's steps across it (a drag narrows it), a filter expression and the scope and protocol beside it, and the sessions as a
 * table you sort, each opening in place to what was said, its packets and its stream. The map of who talked to whom is one switch away.
 */
export function PacketCapture({ runId, artifacts, rows, onOpenStep }: { runId: string; artifacts: RunDetailArtifact[]; rows: StepRow[]; onOpenStep: (seq: number) => void }) {
  const actions = useMemo(() => rows.map((row) => row.action), [rows]);
  const preferred = useCaptureChoice(runId, artifacts, actions);
  const [picked, setPicked] = useState<string>();
  const selected = artifacts.find((artifact) => artifact.name === picked) ?? artifacts.find((artifact) => artifact.name === preferred.name) ?? (preferred.ready ? artifacts[0] : undefined);
  const [analysis, setAnalysis] = useState<PacketCaptureAnalysis>();
  const [error, setError] = useState<string>();
  const [view, setView] = useState<"sessions" | "map">("sessions");
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState<Scope>("all");
  const [protocol, setProtocol] = useState("all");
  const [plaintext, setPlaintext] = useState(false);
  const [range, setRange] = useState<Range | null>(null);
  const [sort, setSort] = useState<{ key: Sort; down: boolean }>({ key: "start", down: false });
  const [open, setOpen] = useState<string | undefined>();

  useEffect(() => {
    if (!selected) return;
    let stale = false;
    setAnalysis(undefined); setError(undefined); setQuery(""); setScope("all"); setProtocol("all"); setPlaintext(false); setRange(null); setOpen(undefined);
    loadPacketAnalysis(runId, selected.name).then((value: PacketCaptureAnalysis) => { if (!stale) setAnalysis(value); }).catch((reason: Error) => { if (!stale) setError(reason.message); });
    return () => { stale = true; };
  }, [runId, selected?.name]);

  const parsed = useMemo(() => parseFilter(query), [query]);
  const visible = useMemo(() => (analysis?.packets ?? []).filter((packet) => matchesFilter(packet, parsed.terms) && (protocol === "all" || packet.protocol === protocol) && (!plaintext || Boolean(packet.payload_text)) && toneOf(packet, scope) && (!range || (packet.timestamp != null && packet.timestamp >= range.start && packet.timestamp <= range.end))), [analysis, parsed.terms, protocol, plaintext, scope, range]);
  const conversations = useMemo(() => buildConversations(visible), [visible]);
  const origin = useMemo(() => Math.min(...(analysis?.packets ?? []).map((packet) => packet.timestamp ?? Infinity)), [analysis]);
  const sorted = useMemo(() => {
    const value = (conversation: Conversation) => (sort.key === "start" ? conversation.start : sort.key === "packets" ? conversation.packets.length : sort.key === "bytes" ? conversation.bytes : conversation.end - conversation.start);
    return [...conversations].sort((a, b) => (value(a) - value(b)) * (sort.down ? -1 : 1));
  }, [conversations, sort]);

  // The step behind each request of each session: found once, here, so the table can show it without opening the session.
  const stepLike = useMemo(() => rows.filter((row) => row.kind === "http").map((row) => ({ seq: row.seq, timestamp: row.time, method: row.method, path: row.path })), [rows]);
  const linked = useMemo(() => {
    const byConversation = new Map<string, Map<string, number>>();
    for (const conversation of conversations) {
      if (conversation.plaintext === 0) continue;
      const found = new Map<string, number>();
      for (const exchange of buildExchanges(followStream(conversation))) { const step = linkStep(exchange, stepLike); if (step) found.set(exchange.id, step.seq); }
      if (found.size > 0) byConversation.set(conversation.id, found);
    }
    return byConversation;
  }, [conversations, stepLike]);

  const filtering = parsed.terms.length > 0 || protocol !== "all" || plaintext || scope !== "all" || range != null;
  const clear = () => { setQuery(""); setScope("all"); setProtocol("all"); setPlaintext(false); setRange(null); };
  const flows = useMemo(() => {
    if (!analysis) return [];
    if (!filtering) return analysis.flows;
    const totals = new Map<string, PacketCaptureAnalysis["flows"][number]>();
    for (const packet of visible) {
      const source = packet.source_port != null ? `${packet.source_ip}:${packet.source_port}` : (packet.source_ip ?? "unknown");
      const destination = packet.destination_port != null ? `${packet.destination_ip}:${packet.destination_port}` : (packet.destination_ip ?? "unknown");
      const key = `${source}|${destination}|${packet.protocol}`;
      const flow = totals.get(key) ?? { source, destination, protocol: packet.protocol, packets: 0, bytes: 0 };
      flow.packets += 1; flow.bytes += packet.length; totals.set(key, flow);
    }
    return [...totals.values()];
  }, [analysis, filtering, visible]);

  const head = (key: Sort, label: string, className?: string) => (
    <TableHead className={className}><button type="button" onClick={() => setSort((current) => ({ key, down: current.key === key ? !current.down : false }))} className="inline-flex items-center gap-1 border-0 bg-transparent p-0 font-[inherit] text-[inherit] shadow-none hover:text-foreground">{label}{sort.key === key && (sort.down ? <ArrowDown className="size-3" aria-hidden /> : <ArrowUp className="size-3" aria-hidden />)}</button></TableHead>
  );

  if (!selected && preferred.ready) return <p className="m-0 p-6 text-sm text-muted-foreground">{t("이 Run에는 패킷 캡처가 없습니다.")}</p>;
  if (error) return <p className="m-0 p-6 text-sm text-[var(--destructive-solid)]">{error}</p>;
  if (!analysis || !selected) return <div className="grid gap-3"><Skeleton className="h-12 w-full" /><Skeleton className="h-28 w-full" /><Skeleton className="h-64 w-full" /></div>;
  const plaintextSessions = conversations.filter((conversation) => conversation.plaintext > 0).length;
  const span = Number.isFinite(origin) ? Math.max(...analysis.packets.map((packet) => packet.timestamp ?? origin)) - origin : 0;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-lg border border-border bg-card px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          {artifacts.length > 1 ? <select value={selected.name} onChange={(event) => setPicked(event.target.value)} aria-label={t("캡처 선택")} className="h-7 rounded-md border border-border bg-background px-2 font-mono text-xs">{artifacts.map((artifact) => <option key={artifact.name} value={artifact.name}>{artifact.name.split("/").pop()}</option>)}</select> : <span className="font-mono text-xs font-medium">{selected.name.split("/").pop()}</span>}
          <span className="tabular-nums"><b className="font-semibold">{(filtering ? visible.length : analysis.packet_count).toLocaleString()}</b> <span className="text-muted-foreground">{t("패킷")}{filtering ? ` / ${analysis.packet_count.toLocaleString()}` : ""}</span></span>
          <span className="tabular-nums"><b className="font-semibold">{formatBytes(analysis.captured_bytes)}</b> <span className="text-muted-foreground">{t("용량")}</span></span>
          <span className="tabular-nums"><b className="font-semibold">{formatDuration(range ? range.end - range.start : span)}</b> <span className="text-muted-foreground">{t("길이")}</span></span>
          <span className="tabular-nums"><b className="font-semibold">{conversations.length}</b> <span className="text-muted-foreground">{t("세션")}</span></span>
          {plaintextSessions > 0 && <span className="inline-flex items-center gap-1.5 text-muted-foreground"><Lock className="size-3.5" aria-hidden />{t("평문 세션")} <span className="tabular-nums">{plaintextSessions}</span></span>}
        </div>
        <Button asChild variant="outline" size="sm" className="h-7 gap-1.5"><a href={artifactDownloadUrl(runId, selected.name)} download={selected.name.split("/").pop()}><Download className="size-3.5" aria-hidden />{selected.name.split(".").pop()?.toUpperCase()}</a></Button>
      </div>

      <div className="rounded-lg border border-border bg-card px-3 pb-2 pt-2">
        <Histogram analysis={analysis} rows={rows} range={range} onRange={setRange} />
        <p className="m-0 flex flex-wrap items-center gap-x-4 gap-y-1 px-1 pt-2 text-xs text-muted-foreground">
          {TONES.map((tone) => <span key={tone} className="inline-flex items-center gap-1.5"><i className="size-2 rounded-sm" style={{ background: TONE_FILL[tone] }} aria-hidden />{tone.toUpperCase()}</span>)}
          <span aria-hidden>·</span>
          {(["goal", "violation", "blocked"] as const).map((verdict) => <span key={verdict} className="inline-flex items-center gap-1.5"><svg width="10" height="10" viewBox="0 0 10 10" aria-hidden><MarkShape verdict={verdict} x={5} y={5} /></svg>{t(MARKS[verdict].label)}</span>)}
          <span className="ml-auto">{t("막대를 끌면 그 구간만 표시")}</span>
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <label className="relative min-w-64 flex-1"><Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden /><input value={query} onChange={(event) => setQuery(event.target.value)} aria-label={t("패킷 필터")} placeholder={t("필터  예) ip == 10.0.0.5 && port.dst == 3000")} className={cn("h-8 w-full rounded-md border bg-background pl-8 pr-2 font-mono text-xs", parsed.error ? "border-[var(--destructive-solid)]" : "border-border")} /></label>
        <Segmented size="sm" label={t("범위")} value={scope} onChange={setScope} options={[{ value: "all", label: t("전체") }, { value: "inside", label: t("랩 내부") }, { value: "outside", label: t("랩 외부") }]} />
        <FacetSelect label={t("프로토콜")} options={analysis.protocols.map((item) => ({ value: item.protocol, label: item.protocol, count: item.packets }))} selected={protocol === "all" ? new Set<string>() : new Set([protocol])} onChange={(next) => { const added = [...next].filter((value) => value !== protocol); setProtocol(next.size === 0 ? "all" : (added[0] ?? [...next][0])); }} />
        <Button type="button" variant={plaintext ? "default" : "outline"} size="sm" className="h-8 gap-1.5" aria-pressed={plaintext} onClick={() => setPlaintext(!plaintext)}><Lock className="size-3.5" aria-hidden />{t("평문만")}</Button>
        {filtering && <button type="button" onClick={clear} className="inline-flex items-center gap-1 border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline"><X className="size-3" aria-hidden />{t("필터 해제")}</button>}
        <Segmented size="sm" label={t("보기")} value={view} onChange={setView} options={[{ value: "sessions", label: t("세션"), count: conversations.length }, { value: "map", label: t("연결 맵") }]} className="ml-auto" />
      </div>
      {parsed.error && <p className="m-0 text-xs text-[var(--destructive-solid)]">{parsed.error}</p>}

      {view === "map" ? (
        <div className="overflow-hidden rounded-lg border border-border bg-card"><PacketFlowGraph key={analysis.name + String(filtering)} flows={flows} packets={visible} selectedHost={/^ip == (\S+)$/.exec(query.trim())?.[1]} onSelectHost={(host) => setQuery(host ? `ip == ${host}` : "")} onShowPackets={(expression) => { setQuery(expression); setView("sessions"); }} /></div>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-border bg-card">
          <Table className="min-w-[860px]">
            <TableHeader>
              <TableRow>
                <TableHead className="w-8" />
                {head("start", t("시작"), "w-24")}
                <TableHead className="w-20">{t("프로토콜")}</TableHead>
                <TableHead>{t("출발지")}</TableHead>
                <TableHead>{t("목적지")}</TableHead>
                {head("packets", t("패킷"), "w-20 text-right")}
                {head("bytes", t("바이트"), "w-24 text-right")}
                {head("duration", t("지속"), "w-24 text-right")}
                <TableHead className="w-28">{t("액션")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sorted.length === 0 && <TableRow><TableCell colSpan={9} className="py-10 text-center text-muted-foreground">{t("조건에 맞는 세션이 없습니다.")}</TableCell></TableRow>}
              {sorted.map((conversation) => {
                const expanded = open === conversation.id;
                const steps = linked.get(conversation.id);
                const seqs = steps ? [...new Set(steps.values())] : [];
                return (
                  <Fragment key={conversation.id}>
                    <RowContextMenu title={`${conversation.client} → ${conversation.server}`} entries={[
                      { label: t("이 출발지 호스트만 보기"), icon: Filter, onSelect: () => setQuery(`ip == ${conversation.clientIp}`) },
                      { label: t("이 목적지 호스트만 보기"), icon: Filter, onSelect: () => setQuery(`ip == ${conversation.serverIp}`) },
                      conversation.serverPort != null && { label: t("이 포트만 보기"), icon: Filter, onSelect: () => setQuery(`port == ${conversation.serverPort}`) },
                      seqs.length > 0 && "separator",
                      seqs.length > 0 && { label: t("연결된 액션 열기") + ` #${stepNo(seqs[0])}`, icon: ArrowUpRight, onSelect: () => onOpenStep(seqs[0]) },
                      "separator",
                      { label: t("출발지 주소 복사"), icon: Copy, onSelect: () => copyText(conversation.client) },
                      { label: t("목적지 주소 복사"), icon: Copy, onSelect: () => copyText(conversation.server) },
                    ]}>
                    <TableRow onClick={() => setOpen(expanded ? undefined : conversation.id)} onKeyDown={(event) => { if (event.key === "Enter") setOpen(expanded ? undefined : conversation.id); }} tabIndex={0} data-state={expanded ? "selected" : undefined} className="cursor-pointer outline-none focus-visible:bg-accent/60">
                      <TableCell className="text-muted-foreground">{expanded ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}</TableCell>
                      <TableCell className="whitespace-nowrap font-mono text-xs tabular-nums text-muted-foreground">+{formatDuration(Math.max(conversation.start - origin, 0))}</TableCell>
                      <TableCell><span className="inline-flex items-center gap-1.5"><i className="size-2 rounded-sm" style={{ background: TONE_FILL[protocolTone(conversation.protocol)] }} aria-hidden /><span className="font-mono text-xs">{conversation.protocol}</span>{conversation.plaintext > 0 && <Lock className="size-3 text-[var(--warning-solid)]" aria-label={t("평문")} />}</span></TableCell>
                      <TableCell className="max-w-0 text-sm"><Endpoint address={conversation.clientIp} port={conversation.clientPort} /></TableCell>
                      <TableCell className="max-w-0 text-sm"><Endpoint address={conversation.serverIp} port={conversation.serverPort} /></TableCell>
                      <TableCell className="text-right tabular-nums">{conversation.packets.length.toLocaleString()}</TableCell>
                      <TableCell className="text-right tabular-nums text-muted-foreground">{formatBytes(conversation.bytes)}</TableCell>
                      <TableCell className="text-right tabular-nums text-muted-foreground">{formatDuration(conversation.end - conversation.start)}</TableCell>
                      <TableCell><span className="flex flex-wrap gap-1">{seqs.slice(0, 3).map((seq) => <button key={seq} type="button" onClick={(event) => { event.stopPropagation(); onOpenStep(seq); }} className="rounded-md border border-border bg-transparent px-1.5 py-0.5 font-mono text-xs tabular-nums shadow-none hover:bg-accent">#{stepNo(seq)}</button>)}{seqs.length > 3 && <span className="text-xs text-muted-foreground">+{seqs.length - 3}</span>}</span></TableCell>
                    </TableRow>
                    </RowContextMenu>
                    {expanded && <TableRow className="hover:bg-transparent"><TableCell colSpan={9} className="p-0"><PacketSession conversation={conversation} origin={origin} steps={steps ?? new Map()} onOpenStep={onOpenStep} /></TableCell></TableRow>}
                  </Fragment>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
