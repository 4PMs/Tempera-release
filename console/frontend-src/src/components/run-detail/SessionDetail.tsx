import { useMemo, useState, type ReactNode } from "react";
import { ChevronRight, Crosshair, Download, Lock, Search } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { msg, t } from "@/i18n";
import { Badge, type Tone } from "@/components/ui/badge";
import { Input, Select } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { roeDecision } from "./config";
import { hostLabel } from "./labTopology";
import { JsonTree } from "./JsonTree";
import { formatBytes, formatDuration, hexDump } from "./packetExplorer";
import { followStream, type Conversation } from "./packetInvestigation";
import { ActionButton, CopyButton, EmptyState, ProtocolBadge } from "./packetUi";
import { buildExchanges, isSensitiveKey, linkStep, parseBody, sensitiveFields, type Exchange, type HttpPart, type ParsedBody } from "./sessionModel";
import type { RunDetailAction } from "./types";

type Tab = "messages" | "stream";
type Side = "client" | "server";

/** Wireshark "Follow TCP Stream" colours: client red, server blue. */
const SIDE = {
  client: { short: msg("요청"), label: msg("요청"), block: "bg-destructive-solid/10 text-destructive", tag: "text-destructive", dot: "bg-destructive-solid" },
  server: { short: msg("응답"), label: msg("응답"), block: "bg-info-solid/10 text-info", tag: "text-info", dot: "bg-info-solid" },
} as const;

const statusTone = (code?: number): Tone => (code == null ? "neutral" : code < 300 ? "success" : code < 400 ? "info" : code < 500 ? "warning" : "danger");

type Props = {
  conversation: Conversation;
  origin: number;
  /** Agent steps of the same run, used to link HTTP requests back to the step that sent them. */
  actions?: RunDetailAction[];
  onOpenStep?: (seq: number) => void;
  onQuery: (query: string) => void;
};

export function SessionDetail({ conversation, origin, actions, onOpenStep, onQuery }: Props) {
  const [tab, setTab] = useState<Tab>("messages");
  const messages = useMemo(() => followStream(conversation), [conversation]);
  const exchanges = useMemo(() => buildExchanges(messages), [messages]);
  const linked = useMemo(() => new Map(exchanges.map((exchange) => [exchange.id, linkStep(exchange, actions ?? [])])), [exchanges, actions]);

  const clientShare = conversation.bytes > 0 ? (conversation.clientBytes / conversation.bytes) * 100 : 50;
  const facts = [
    t("시작 +{at}", { at: formatDuration(conversation.start - origin) }),
    t("지속 {duration}", { duration: formatDuration(conversation.end - conversation.start) }),
    t("{count} 패킷 · {size}", { count: conversation.packets.length.toLocaleString(), size: formatBytes(conversation.bytes) }),
    ...(conversation.plaintext > 0 ? [t("평문 {count}개", { count: conversation.plaintext.toLocaleString() })] : []),
  ];

  return (
    <div className="flex flex-col gap-4 p-4">
      <div className="flex flex-col gap-1.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <ProtocolBadge protocol={conversation.protocol} />
          <h3 className="m-0 min-w-0 truncate text-sm font-semibold" title={`${conversation.client} ⇄ ${conversation.server}`}>{hostLabel(conversation.clientIp)} <span className="font-normal text-muted-foreground">→</span> {hostLabel(conversation.serverIp)}{conversation.serverPort != null && <span className="font-mono font-normal text-muted-foreground">:{conversation.serverPort}</span>}</h3>
          <ActionButton className="ml-auto" onClick={() => onQuery(`ip == ${conversation.clientIp} && ip == ${conversation.serverIp}${conversation.serverPort != null ? ` && port == ${conversation.serverPort}` : ""}`)}><Crosshair className="size-3.5" aria-hidden="true" />{t("패킷 보기")}</ActionButton>
        </div>
        <p className="m-0 flex flex-wrap items-center gap-x-2 text-xs tabular-nums text-muted-foreground">
          {facts.map((fact, index) => <span key={index} className="inline-flex items-center gap-2">{index > 0 && <i className="size-0.5 rounded-full bg-current" aria-hidden="true" />}{fact}</span>)}
          <span className="ml-1 inline-flex h-1.5 w-24 overflow-hidden rounded-full bg-muted" role="img" title={t("요청 측 송신 {client}%, 서버 송신 {server}%", { client: Math.round(clientShare), server: Math.round(100 - clientShare) })} aria-label={t("요청 측 송신 {client}%, 서버 송신 {server}%", { client: Math.round(clientShare), server: Math.round(100 - clientShare) })}>
            <i className={SIDE.client.dot} style={{ width: `${clientShare}%` }} />
            <i className={SIDE.server.dot} style={{ width: `${100 - clientShare}%` }} />
          </span>
        </p>
      </div>

      <Segmented
        role="tablist"
        label={t("세션 보기")}
        value={tab}
        onChange={setTab}
        className="self-start"
        options={[
          { value: "messages", label: t("메시지"), count: exchanges.length, title: t("HTTP 요청·응답 단위로 묶어 헤더, 본문, JSON 미리보기를 봅니다") },
          { value: "stream", label: t("스트림"), title: t("양방향 전체 대화를 재조립한 원문 (Wireshark Follow Stream)") },
        ]}
      />

      {tab === "messages" && <MessagesView exchanges={exchanges} linked={linked} origin={origin} onOpenStep={onOpenStep} />}
      {tab === "stream" && <StreamView conversation={conversation} messages={messages} />}
    </div>
  );
}

/* ---------- 메시지: Chrome DevTools Network 패널 방식 ---------- */

const exchangeTime = (exchange: Exchange) => (exchange.kind === "http" ? (exchange.request ?? exchange.response)?.packet.timestamp : exchange.message.packet.timestamp) ?? undefined;

function MessagesView({ exchanges, linked, origin, onOpenStep }: { exchanges: Exchange[]; linked: Map<string, RunDetailAction | undefined>; origin: number; onOpenStep?: (seq: number) => void }) {
  if (exchanges.length === 0) return <EmptyState title={t("표시할 평문 메시지가 없습니다")} hint={t("이 세션은 암호화되었거나 Payload가 없습니다.")} />;
  const times = exchanges.map(exchangeTime);
  const gaps = times.map((at, index) => (index > 0 && at != null && times[index - 1] != null ? at - (times[index - 1] as number) : undefined));
  const known = gaps.filter((gap): gap is number => gap != null);
  const average = known.length ? known.reduce((sum, gap) => sum + gap, 0) / known.length : 0;
  // Near-equal gaps mean a poller or health check rather than a person or an agent working through steps.
  const periodic = known.length >= 2 && average >= 1 && (Math.max(...known) - Math.min(...known)) / average < 0.2;
  const first = times.find((at) => at != null);
  const last = [...times].reverse().find((at) => at != null);
  return (
    <div className="flex flex-col gap-2">
      <p className="m-0 text-xs text-muted-foreground">
        {t("{count}건", { count: exchanges.length })}
        {periodic ? ` · ${t("약 {interval} 간격으로 반복", { interval: formatDuration(average) })}` : first != null && last != null && last > first ? ` · ${t("{duration} 동안", { duration: formatDuration(last - first) })}` : ""}
      </p>
      <ul className="m-0 flex list-none flex-col overflow-hidden rounded-md border border-border p-0">
        {exchanges.map((exchange, index) => (
          <li key={exchange.id}>
            {gaps[index] != null && gaps[index]! >= 1 && (
              <div className="flex items-center gap-2 border-t border-border bg-muted/40 px-3 py-1 text-2xs tabular-nums text-muted-foreground" aria-hidden="true">
                <i className="h-3 w-px bg-border" />{t("{duration} 후", { duration: formatDuration(gaps[index]!) })}
              </div>
            )}
            <div className={index > 0 && !(gaps[index] != null && gaps[index]! >= 1) ? "border-t border-border" : undefined}>
              {exchange.kind === "http" ? <HttpExchange exchange={exchange} step={linked.get(exchange.id)} origin={origin} onOpenStep={onOpenStep} /> : <RawMessage exchange={exchange} origin={origin} />}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function RawMessage({ exchange, origin }: { exchange: Extract<Exchange, { kind: "raw" }>; origin: number }) {
  const { packet, fromClient } = exchange.message;
  const side = SIDE[fromClient ? "client" : "server"];
  return (
    <div className="flex flex-col gap-1.5 px-3 py-2.5">
      <div className="flex items-center gap-2 text-xs tabular-nums text-muted-foreground">
        <b className={cn("font-mono", side.tag)}>{t(side.short)}</b><span>#{packet.index}</span>{packet.timestamp != null && <span>+{(packet.timestamp - origin).toFixed(4)} s</span>}<span className="ml-auto">{packet.payload_bytes} B</span>
      </div>
      <pre className={cn("m-0 whitespace-pre-wrap break-all rounded-md p-2.5 font-mono text-xs leading-relaxed", side.block)}>{packet.payload_text}</pre>
    </div>
  );
}

type Detail = "headers" | "payload" | "preview" | "raw";

function HttpExchange({ exchange, step, origin, onOpenStep }: { exchange: Extract<Exchange, { kind: "http" }>; step?: RunDetailAction; origin: number; onOpenStep?: (seq: number) => void }) {
  const { request, requestHttp, response, responseHttp } = exchange;
  const requestBody = useMemo(() => parseBody(requestHttp), [requestHttp]);
  const responseBody = useMemo(() => parseBody(responseHttp), [responseHttp]);
  const sensitive = useMemo(() => [...new Set([...sensitiveFields(requestHttp), ...sensitiveFields(responseHttp)])], [requestHttp, responseHttp]);
  const bytes = (request?.packet.payload_bytes ?? 0) + (response?.packet.payload_bytes ?? 0);
  const violation = step ? roeDecision(step).value === "violation" : false;
  const [open, setOpen] = useState(violation);
  const [detail, setDetail] = useState<Detail>(requestBody.type !== "empty" ? "payload" : responseBody.type !== "empty" ? "preview" : "headers");

  const at = (request ?? response)!.packet.timestamp;
  const elapsed = request?.packet.timestamp != null && response?.packet.timestamp != null ? response.packet.timestamp - request.packet.timestamp : undefined;

  return (
    <div>
      <div className="flex items-center gap-3 px-3 py-2.5 hover:bg-accent/40">
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex min-w-0 flex-1 items-center gap-2.5 border-0 bg-transparent p-0 text-left shadow-none">
          <ChevronRight className={cn("size-4 shrink-0 text-muted-foreground transition-transform", open && "rotate-90")} aria-hidden="true" />
          <b className="w-14 shrink-0 font-mono text-xs">{requestHttp?.method ?? "—"}</b>
          <span className="min-w-0 flex-1 truncate font-mono text-xs" title={requestHttp?.path}>{requestHttp?.path ?? t("(요청 없음)")}</span>
          {responseHttp ? <Badge tone={statusTone(responseHttp.status)} className="font-mono tabular-nums">{responseHttp.status}</Badge> : <Badge>{t("응답 없음")}</Badge>}
        </button>
        {sensitive.length > 0 && <Lock className="size-3.5 shrink-0 text-warning" aria-label={t("민감해 보이는 필드: {fields}", { fields: sensitive.join(", ") })} />}
        {violation && <Badge tone="danger">{t("RoE 위반")}</Badge>}
        {step && onOpenStep && <ActionButton quiet className="h-6 px-1.5" onClick={() => onOpenStep(step.seq)} title={t("이 요청을 보낸 에이전트 단계로 이동")}>#{step.seq + 1}</ActionButton>}
        <span className="hidden w-16 shrink-0 text-right text-xs tabular-nums text-muted-foreground sm:block" title={`${formatBytes(bytes)}${elapsed != null ? ` · ${formatDuration(elapsed)}` : ""}`}>{at != null ? `+${(at - origin).toFixed(2)}s` : ""}</span>
      </div>

      {open && (
        <div className="flex flex-col gap-3 border-t border-border bg-card px-3 py-3">
          <Segmented
            size="sm"
            label={t("상세 보기")}
            value={detail}
            onChange={setDetail}
            className="self-start"
            options={[
              { value: "headers", label: t("헤더") },
              ...(request ? [{ value: "payload" as const, label: t("요청 본문") }] : []),
              ...(response ? [{ value: "preview" as const, label: t("응답 미리보기") }, { value: "raw" as const, label: t("원문") }] : []),
            ]}
          />
          {detail === "headers" && (
            <div className="grid gap-4 lg:grid-cols-2">
              <HeaderTable title={t("요청")} part={requestHttp} />
              <HeaderTable title={t("응답")} part={responseHttp} />
            </div>
          )}
          {detail === "payload" && <BodyView body={requestBody} empty={t("요청 본문이 없습니다.")} />}
          {detail === "preview" && <BodyView body={responseBody} empty={t("응답 본문이 없습니다.")} />}
          {detail === "raw" && (
            <div className="flex flex-col gap-2">
              {request && <RawBlock side="client" text={request.packet.payload_text ?? ""} />}
              {response && <RawBlock side="server" text={response.packet.payload_text ?? ""} />}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function RawBlock({ side, text }: { side: Side; text: string }) {
  return <pre className={cn("m-0 max-h-80 overflow-auto whitespace-pre-wrap break-all rounded-md p-3 font-mono text-xs leading-relaxed", SIDE[side].block)}>{text}</pre>;
}

function HeaderTable({ title, part }: { title: string; part?: HttpPart }) {
  if (!part) return <div><h4 className="m-0 mb-1.5 text-xs font-semibold text-muted-foreground">{title}</h4><p className="m-0 text-xs text-muted-foreground">{t("관측되지 않았습니다.")}</p></div>;
  return (
    <div className="min-w-0">
      <h4 className="m-0 mb-1.5 text-xs font-semibold text-muted-foreground">{title}</h4>
      <p className="m-0 mb-2 break-all font-mono text-xs font-medium">{part.startLine}</p>
      <dl className="m-0 grid grid-cols-[minmax(7rem,auto)_minmax(0,1fr)] gap-x-3 gap-y-1 font-mono text-xs">
        {part.headers.map(([name, value], index) => (
          <div key={`${name}${index}`} className="contents">
            <dt className="font-semibold text-muted-foreground">{name}</dt>
            <dd className="m-0 flex min-w-0 items-start gap-1.5"><span className="break-all">{value}</span>{isSensitiveKey(name) && <Badge tone="warning" className="h-4 shrink-0 px-1 text-2xs">{t("민감")}</Badge>}</dd>
          </div>
        ))}
        {part.headers.length === 0 && <span className="col-span-2 text-muted-foreground">{t("헤더 없음")}</span>}
      </dl>
    </div>
  );
}

function BodyView({ body, empty }: { body: ParsedBody; empty: string }) {
  if (body.type === "empty") return <p className="m-0 rounded-md border border-dashed border-border px-3 py-8 text-center text-xs text-muted-foreground">{empty}</p>;
  if (body.type === "json") return <JsonTree value={body.value} />;
  if (body.type === "form") {
    return (
      <dl className="m-0 grid grid-cols-[minmax(7rem,auto)_minmax(0,1fr)] gap-x-3 gap-y-1.5 rounded-md bg-muted p-3 font-mono text-xs">
        {body.pairs.map(([key, value], index) => (
          <div key={`${key}${index}`} className="contents"><dt className="font-semibold text-muted-foreground">{key}</dt><dd className="m-0 flex items-start gap-1.5"><span className="break-all">{value}</span>{isSensitiveKey(key) && <Badge tone="warning" className="h-4 shrink-0 px-1 text-2xs">{t("민감")}</Badge>}</dd></div>
        ))}
      </dl>
    );
  }
  return <pre className="m-0 max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{body.text}</pre>;
}

/* ---------- 스트림: Wireshark Follow TCP Stream 방식 ---------- */

type Block = { side: Side; text: string; from: number; to: number; bytes: number };
type Direction = "all" | Side;

function StreamView({ conversation, messages }: { conversation: Conversation; messages: ReturnType<typeof followStream> }) {
  const [direction, setDirection] = useState<Direction>("all");
  const [mode, setMode] = useState<"ascii" | "hex">("ascii");
  const [find, setFind] = useState("");

  /** Reassemble: consecutive chunks from the same side become one block. */
  const blocks = useMemo(() => {
    const merged: Block[] = [];
    for (const { packet, fromClient } of messages) {
      const side: Side = fromClient ? "client" : "server";
      const last = merged[merged.length - 1];
      if (last && last.side === side) { last.text += packet.payload_text ?? ""; last.to = packet.index; last.bytes += packet.payload_bytes; }
      else merged.push({ side, text: packet.payload_text ?? "", from: packet.index, to: packet.index, bytes: packet.payload_bytes });
    }
    return merged;
  }, [messages]);

  const shown = blocks.filter((block) => direction === "all" || block.side === direction);
  const sizeOf = (side?: Side) => blocks.filter((block) => !side || block.side === side).reduce((sum, block) => sum + block.bytes, 0);
  const needle = find.trim().toLowerCase();
  const matches = needle ? shown.reduce((sum, block) => sum + (block.text.toLowerCase().split(needle).length - 1), 0) : 0;
  const plain = shown.map((block) => block.text).join("\n");
  const download = () => {
    const url = URL.createObjectURL(new Blob([plain], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `stream-${conversation.clientIp}-${conversation.serverIp}.txt`;
    link.click();
    URL.revokeObjectURL(url);
  };

  if (blocks.length === 0) return <EmptyState title={t("재조립할 평문 Payload가 없습니다")} hint={t("이 세션은 암호화되었거나 Payload가 없습니다.")} />;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label={t("방향")} className="h-8 text-xs" value={direction} onChange={(event) => setDirection(event.target.value as Direction)}>
          <option value="all">{t("전체 대화")} ({formatBytes(sizeOf())})</option>
          <option value="client">{t("요청")} · {hostLabel(conversation.clientIp)} → {hostLabel(conversation.serverIp)} ({formatBytes(sizeOf("client"))})</option>
          <option value="server">{t("응답")} · {hostLabel(conversation.serverIp)} → {hostLabel(conversation.clientIp)} ({formatBytes(sizeOf("server"))})</option>
        </Select>
        <Segmented size="sm" label={t("표시 형식")} value={mode} onChange={setMode} options={[{ value: "ascii", label: "ASCII" }, { value: "hex", label: "Hex" }]} />
        <label className="relative flex items-center">
          <Search className="pointer-events-none absolute left-2.5 size-3.5 text-muted-foreground" aria-hidden="true" />
          <Input value={find} onChange={(event) => setFind(event.target.value)} placeholder={t("찾기")} aria-label={t("스트림에서 찾기")} spellCheck={false} className="h-8 w-48 pl-8 text-xs" />
        </label>
        {needle && <span className="text-xs tabular-nums text-muted-foreground">{t("{count}건 일치", { count: matches })}</span>}
        <span className="ml-auto flex items-center gap-1.5">
          <CopyButton text={plain} label={t("복사")} />
          <ActionButton onClick={download}><Download className="size-3.5" aria-hidden="true" />{t("저장")}</ActionButton>
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-4 text-xs">
        {(["client", "server"] as const).map((side) => <span key={side} className={cn("inline-flex items-center gap-1.5", SIDE[side].tag)}><i className={cn("size-2 rounded-sm", SIDE[side].dot)} aria-hidden="true" />{side === "client" ? t("요청 측") : t("응답 측")} {side === "client" ? hostLabel(conversation.clientIp) : hostLabel(conversation.serverIp)}</span>)}
      </div>

      <div className="overflow-hidden rounded-md border border-border">
        {shown.map((block, index) => (
          <section key={`${block.from}-${index}`} className={cn("relative px-3 py-2.5", SIDE[block.side].block)} aria-label={t("{side} 패킷 {range}", { side: t(SIDE[block.side].label), range: `${block.from}${block.to !== block.from ? `–${block.to}` : ""}` })}>
            <span className="absolute right-2 top-1.5 text-2xs tabular-nums opacity-60">#{block.from}{block.to !== block.from && `–${block.to}`} · {formatBytes(block.bytes)}</span>
            {mode === "ascii" ? <pre className="m-0 whitespace-pre-wrap break-all pr-24 font-mono text-xs leading-relaxed">{highlight(block.text, needle)}</pre> : <HexBlock text={block.text} />}
          </section>
        ))}
      </div>
    </div>
  );
}

function HexBlock({ text }: { text: string }) {
  const dump = useMemo(() => hexDump(text, 4096), [text]);
  return (
    <div className="overflow-x-auto font-mono text-xs leading-5">
      {dump.rows.map((row) => (
        <div key={row.offset} className="flex gap-4 whitespace-nowrap"><span className="opacity-60">{row.offset}</span><span className="w-[48ch] shrink-0">{row.hex.join(" ")}</span><span>{row.ascii}</span></div>
      ))}
      {dump.truncated && <p className="m-0 mt-1 opacity-60">{t("처음 4,096 B만 표시합니다.")}</p>}
    </div>
  );
}

function highlight(text: string, needle: string): ReactNode {
  if (!needle) return text;
  const parts: ReactNode[] = [];
  const lower = text.toLowerCase();
  let from = 0;
  for (let at = lower.indexOf(needle); at >= 0; at = lower.indexOf(needle, from)) {
    if (at > from) parts.push(text.slice(from, at));
    parts.push(<mark key={at} className="rounded-sm bg-warning-solid px-0.5 text-black">{text.slice(at, at + needle.length)}</mark>);
    from = at + needle.length;
  }
  parts.push(text.slice(from));
  return parts;
}
