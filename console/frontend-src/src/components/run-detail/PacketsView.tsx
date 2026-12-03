import { useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import { ChevronLeft, ChevronRight, Lock, MessagesSquare, X } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { SortableHead, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { PacketCapturePacket } from "./types";
import { endpoint, formatBytes, hexDump, serviceName } from "./packetExplorer";
import { ActionButton, CopyButton, EmptyState, Pagination, ProtocolBadge, usePaging } from "./packetUi";

type SortKey = "index" | "length";

type Props = {
  packets: PacketCapturePacket[];
  origin: number;
  query: string;
  onQuery: (query: string) => void;
  onFollow: (packet: PacketCapturePacket) => void;
};

const preview = (text?: string | null) => (text ? text.replace(/\s+/g, " ").trim().slice(0, 80) : "");

export function PacketsView({ packets, origin, query, onQuery, onFollow }: Props) {
  const [openIndex, setOpenIndex] = useState<number>();
  const [sort, setSort] = useState<{ key: SortKey; direction: "asc" | "desc" }>({ key: "index", direction: "asc" });

  const sorted = useMemo(() => [...packets].sort((a, b) => (sort.direction === "asc" ? 1 : -1) * (a[sort.key] - b[sort.key])), [packets, sort]);
  const paging = usePaging(sorted);
  const position = sorted.findIndex((packet) => packet.index === openIndex);
  const open = position >= 0 ? sorted[position] : undefined;

  const toggleSort = (key: SortKey) => setSort((current) => (current.key === key ? { key, direction: current.direction === "asc" ? "desc" : "asc" } : { key, direction: key === "length" ? "desc" : "asc" }));
  const directionOf = (key: SortKey) => (sort.key === key ? sort.direction : null);
  const step = (delta: number) => { const next = sorted[position + delta]; if (next) setOpenIndex(next.index); };
  // Same keys as the session list: j/k or arrows move through packets, Esc closes the panel.
  const onKeyDown = (event: KeyboardEvent) => {
    if (!open || (event.target as HTMLElement).closest("input, select, textarea")) return;
    if (event.key === "ArrowDown" || event.key === "j") { event.preventDefault(); step(1); }
    else if (event.key === "ArrowUp" || event.key === "k") { event.preventDefault(); step(-1); }
    else if (event.key === "Escape") setOpenIndex(undefined);
  };

  if (packets.length === 0) return <EmptyState title={query ? t("조건에 맞는 패킷이 없습니다") : t("표시할 패킷이 없습니다")} hint={query ? t("필터를 조정하거나 초기화해 보세요.") : undefined} />;

  return (
    <div onKeyDown={onKeyDown} className={cn("grid", open && "lg:grid-cols-[minmax(0,1fr)_26rem]")}>
      <div className="min-w-0">
        <div className="overflow-x-auto">
          <Table className="text-xs">
            <TableHeader>
              <TableRow className="bg-muted/40 hover:bg-muted/40">
                <SortableHead direction={directionOf("index")} onSort={() => toggleSort("index")} className={"w-16"}>#</SortableHead>
                <TableHead className="w-28">{t("시간")}</TableHead>
                <TableHead>{t("출발지")}</TableHead>
                <TableHead>{t("목적지")}</TableHead>
                <TableHead className="w-24">{t("프로토콜")}</TableHead>
                <SortableHead direction={directionOf("length")} onSort={() => toggleSort("length")} className="w-20 text-right">{t("길이")}</SortableHead>
                {!open && <TableHead>Payload</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {paging.rows.map((packet) => (
                <TableRow
                  key={packet.index}
                  tabIndex={0}
                  aria-selected={packet.index === openIndex}
                  onClick={() => setOpenIndex(packet.index)}
                  onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setOpenIndex(packet.index); } }}
                  className={cn("cursor-pointer outline-none focus-visible:bg-accent/50", packet.index === openIndex && "bg-accent/60")}
                >
                  <TableCell className="py-2 tabular-nums text-muted-foreground">{packet.index}</TableCell>
                  <TableCell className="whitespace-nowrap py-2 font-mono tabular-nums text-muted-foreground">{packet.timestamp != null ? `+${(packet.timestamp - origin).toFixed(4)}` : "—"}</TableCell>
                  <TableCell className="whitespace-nowrap py-2 font-mono">{endpoint(packet.source_ip, packet.source_port)}</TableCell>
                  <TableCell className="whitespace-nowrap py-2 font-mono">{endpoint(packet.destination_ip, packet.destination_port)}</TableCell>
                  <TableCell className="py-2"><ProtocolBadge protocol={packet.protocol} /></TableCell>
                  <TableCell className="py-2 text-right tabular-nums">{packet.length}</TableCell>
                  {!open && (
                    <TableCell className="max-w-0 py-2">
                      {packet.payload_text
                        ? <span className="flex items-center gap-1.5"><Lock className="size-3 shrink-0 text-warning" aria-label={t("평문 Payload")} /><span className="truncate font-mono text-muted-foreground">{preview(packet.payload_text)}</span></span>
                        : <span className="text-muted-foreground">—</span>}
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <Pagination total={paging.total} page={paging.page} pageSize={paging.size} onPage={paging.setPage} onPageSize={paging.setSize} />
      </div>

      {open && (
        <aside aria-label={t("패킷 #{n} 상세", { n: open.index })} className="min-w-0 border-t border-border lg:max-h-[min(48rem,calc(100vh-8rem))] lg:overflow-y-auto lg:border-l lg:border-t-0">
          <header className="sticky top-0 z-10 flex items-start justify-between gap-3 border-b border-border bg-card px-4 py-3">
            <div className="min-w-0">
              <h3 className="m-0 text-sm font-semibold">{t("패킷 #{n}", { n: open.index })}</h3>
              <p className="m-0 mt-0.5 break-all font-mono text-xs text-muted-foreground">{endpoint(open.source_ip, open.source_port)} → {endpoint(open.destination_ip, open.destination_port)}</p>
            </div>
            <Button variant="ghost" size="icon" className="size-8 shrink-0" aria-label={t("상세 닫기")} onClick={() => setOpenIndex(undefined)}><X /></Button>
          </header>
          <div className="p-4">
            <PacketDetail
              packet={open}
              origin={origin}
              hasPrev={position > 0}
              hasNext={position < sorted.length - 1}
              onStep={step}
              onQuery={onQuery}
              onFollow={onFollow}
            />
          </div>
        </aside>
      )}
    </div>
  );
}

function PacketDetail({ packet, origin, hasPrev, hasNext, onStep, onQuery, onFollow }: Pick<Props, "origin" | "onQuery" | "onFollow"> & { packet: PacketCapturePacket; hasPrev: boolean; hasNext: boolean; onStep: (delta: number) => void }) {
  const [mode, setMode] = useState<"text" | "hex">("text");
  const hex = useMemo(() => (packet.payload_text ? hexDump(packet.payload_text) : undefined), [packet.payload_text]);
  const service = serviceName(packet.destination_port) ?? serviceName(packet.source_port);

  /** Values that narrow the filter when clicked, so the sheet needs no separate action toolbar. */
  const pivot = (value: string, expression?: string): ReactNode => expression
    ? <button type="button" onClick={() => onQuery(expression)} title={t("필터: {expression}", { expression })} className="break-all border-0 bg-transparent p-0 text-left font-mono text-sm text-foreground shadow-none hover:text-primary hover:underline">{value}</button>
    : <span className="break-all font-mono text-sm">{value}</span>;

  const fields: [string, ReactNode][] = [
    [t("프로토콜"), <ProtocolBadge key="p" protocol={packet.protocol} />],
    [t("시각"), pivot(packet.timestamp != null ? `${new Date(packet.timestamp * 1000).toISOString().replace("T", " ").replace("Z", " UTC")} (+${(packet.timestamp - origin).toFixed(6)} s)` : "—")],
    [t("출발지"), pivot(endpoint(packet.source_ip, packet.source_port), packet.source_ip ? `ip == ${packet.source_ip}` : undefined)],
    [t("목적지"), pivot(endpoint(packet.destination_ip, packet.destination_port), packet.destination_ip ? `ip == ${packet.destination_ip}` : undefined)],
    [t("서비스"), pivot(service ?? "—", packet.destination_port != null ? `port == ${packet.destination_port}` : undefined)],
    [t("크기"), pivot(`${packet.length} B · Payload ${packet.payload_bytes} B`)],
  ];

  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center gap-2">
        <Button variant="outline" size="sm" disabled={!hasPrev} onClick={() => onStep(-1)}><ChevronLeft />{t("이전")}</Button>
        <Button variant="outline" size="sm" disabled={!hasNext} onClick={() => onStep(1)}>{t("다음")}<ChevronRight /></Button>
        {packet.source_ip && packet.destination_ip && <ActionButton className="ml-auto" onClick={() => onFollow(packet)}><MessagesSquare className="size-3.5" aria-hidden="true" />{t("세션 보기")}</ActionButton>}
      </div>

      <dl className="m-0 grid grid-cols-[5rem_minmax(0,1fr)] items-center gap-x-4 gap-y-2.5 text-sm">
        {fields.map(([label, value]) => (
          <div key={label} className="contents"><dt className="text-muted-foreground">{label}</dt><dd className="m-0 min-w-0">{value}</dd></div>
        ))}
      </dl>

      <section>
        <div className="mb-2 flex items-center justify-between gap-2">
          <h3 className="m-0 text-sm font-semibold">Payload</h3>
          {packet.payload_text && (
            <div className="flex items-center gap-1.5">
              <Segmented size="sm" label={t("Payload 보기 방식")} value={mode} onChange={setMode} options={[{ value: "text", label: t("텍스트") }, { value: "hex", label: "Hex" }]} />
              <CopyButton text={packet.payload_text} label={t("Payload 복사")} iconOnly />
            </div>
          )}
        </div>
        {!packet.payload_text ? (
          <div className="rounded-md border border-dashed border-border px-3 py-8 text-center text-xs text-muted-foreground">
            {packet.payload_bytes > 0 ? t("{size} Payload는 UTF-8 평문으로 해석되지 않습니다. 암호화되었거나 바이너리 데이터일 수 있습니다.", { size: formatBytes(packet.payload_bytes) }) : t("이 패킷에는 Payload가 없습니다.")}
          </div>
        ) : mode === "text" ? (
          <pre className="m-0 max-h-[28rem] overflow-auto whitespace-pre-wrap break-all rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{packet.payload_text}</pre>
        ) : (
          <div className="max-h-[28rem] overflow-auto rounded-md bg-muted p-3 font-mono text-xs leading-5">
            {hex?.rows.map((row) => (
              <div key={row.offset} className="flex gap-4 whitespace-nowrap">
                <span className="text-muted-foreground">{row.offset}</span>
                <span className="w-[48ch] shrink-0">{row.hex.join(" ")}</span>
                <span className="text-muted-foreground">{row.ascii}</span>
              </div>
            ))}
            {hex?.truncated && <p className="m-0 mt-2 text-muted-foreground">{t("처음 2,048 B만 표시합니다.")}</p>}
          </div>
        )}
      </section>
    </div>
  );
}
