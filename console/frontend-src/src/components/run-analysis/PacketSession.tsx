import { useMemo, useState } from "react";
import { ChevronDown, ChevronRight, ShieldAlert } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Segmented } from "@/components/ui/segmented";
import { JsonTree } from "../run-detail/JsonTree";
import { formatBytes, formatDuration, hexDump, type ExplorerPacket } from "../run-detail/packetExplorer";
import { followStream, type Conversation } from "../run-detail/packetInvestigation";
import { buildExchanges, isSensitiveKey, parseBody, sensitiveFields, type Exchange, type HttpPart } from "../run-detail/sessionModel";
import { stepNo } from "../../utils/stepNo";

type Tab = "messages" | "packets" | "stream";

const Pre = ({ children, tone }: { children: string; tone?: "request" | "response" }) => <pre className={cn("m-0 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-md border p-2.5 font-mono text-xs", tone === "request" ? "border-primary/25 bg-primary/5" : tone === "response" ? "border-border bg-muted/40" : "border-border bg-muted/40")}>{children}</pre>;

/** The headers as name and value, a sensitive one (a token, a cookie) marked so the reader sees it before copying the page. */
function Headers({ part }: { part: HttpPart }) {
  if (part.headers.length === 0) return null;
  return (
    <dl className="m-0 grid grid-cols-[minmax(0,10rem)_minmax(0,1fr)] gap-x-3 gap-y-0.5 font-mono text-xs">
      {part.headers.map(([name, value], index) => (
        <div key={`${name}-${index}`} className="contents"><dt className="truncate text-muted-foreground" title={name}>{name}</dt><dd className="m-0 break-all">{isSensitiveKey(name) ? <span className="inline-flex items-center gap-1 text-[var(--destructive-solid)]"><ShieldAlert className="size-3" aria-hidden />{value}</span> : value}</dd></div>
      ))}
    </dl>
  );
}

function Body({ part }: { part?: HttpPart }) {
  const parsed = parseBody(part);
  if (parsed.type === "empty") return null;
  if (parsed.type === "json") return <div className="max-h-64 overflow-auto"><JsonTree value={parsed.value} /></div>;
  if (parsed.type === "form") return <dl className="m-0 grid grid-cols-[minmax(0,10rem)_minmax(0,1fr)] gap-x-3 gap-y-0.5 font-mono text-xs">{parsed.pairs.map(([key, value], index) => <div key={`${key}-${index}`} className="contents"><dt className="truncate text-muted-foreground">{key}</dt><dd className="m-0 break-all">{isSensitiveKey(key) ? <span className="text-[var(--destructive-solid)]">{value}</span> : value}</dd></div>)}</dl>;
  return <Pre>{parsed.text}</Pre>;
}

/** One request and its response as a row that opens: the line first, the headers and the body when asked. */
function ExchangeRow({ exchange, origin, step, onOpenStep }: { exchange: Exchange; origin: number; step?: number; onOpenStep: (seq: number) => void }) {
  const [open, setOpen] = useState(false);
  if (exchange.kind === "raw") {
    return <div className="flex flex-col gap-1.5 rounded-lg border border-border p-3"><span className="font-mono text-xs text-muted-foreground">#{exchange.message.packet.index} · {exchange.message.fromClient ? "→" : "←"}</span><Pre>{exchange.message.packet.payload_text ?? ""}</Pre></div>;
  }
  const at = exchange.request?.packet.timestamp ?? exchange.response?.packet.timestamp;
  const status = exchange.responseHttp?.status;
  const sensitive = [...sensitiveFields(exchange.requestHttp), ...sensitiveFields(exchange.responseHttp)];
  return (
    <div className="overflow-hidden rounded-lg border border-border">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 border-0 bg-transparent px-3 py-2 text-left shadow-none hover:bg-accent/40">
        {open ? <ChevronDown className="size-4 shrink-0 text-muted-foreground" aria-hidden /> : <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />}
        <b className="shrink-0 font-mono text-xs font-semibold">{exchange.requestHttp?.method ?? "—"}</b>
        <span className="min-w-0 flex-1 truncate font-mono text-xs">{exchange.requestHttp?.path ?? exchange.responseHttp?.startLine}</span>
        {sensitive.length > 0 && <Badge tone="danger">{t("민감 정보")} {sensitive.length}</Badge>}
        {status != null && <span className={cn("shrink-0 font-mono text-xs tabular-nums", status >= 400 ? "text-[var(--destructive-solid)]" : "text-muted-foreground")}>{status}</span>}
        {at != null && <span className="shrink-0 font-mono text-xs tabular-nums text-muted-foreground">+{formatDuration(Math.max(at - origin, 0))}</span>}
        {step != null && <span role="button" tabIndex={0} onClick={(event) => { event.stopPropagation(); onOpenStep(step); }} onKeyDown={(event) => { if (event.key === "Enter") { event.stopPropagation(); onOpenStep(step); } }} className="shrink-0 rounded-md border border-border px-1.5 py-0.5 font-mono text-xs tabular-nums hover:bg-accent">#{stepNo(step)}</span>}
      </button>
      {open && (
        <div className="grid gap-3 border-t border-border bg-muted/20 p-3 lg:grid-cols-2">
          {[["request", exchange.requestHttp], ["response", exchange.responseHttp]].map(([kind, part]) => {
            const http = part as HttpPart | undefined;
            return (
              <section key={kind as string} className="flex min-w-0 flex-col gap-2">
                <h4 className="m-0 text-xs font-semibold text-muted-foreground">{kind === "request" ? t("요청") : t("응답")}</h4>
                {http ? <><p className="m-0 break-all font-mono text-xs font-semibold">{http.startLine}</p><Headers part={http} /><Body part={http} /></> : <p className="m-0 text-xs text-muted-foreground">—</p>}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** The packets of the session as a table; one chosen shows its payload as a hex dump, the way Wireshark's lower pane does. */
function Packets({ conversation, origin }: { conversation: Conversation; origin: number }) {
  const [chosen, setChosen] = useState<number | undefined>();
  const packet = conversation.packets.find((candidate) => candidate.index === chosen);
  const dump = packet?.payload_text ? hexDump(packet.payload_text) : undefined;
  return (
    <div className="flex flex-col gap-2">
      <div className="max-h-64 overflow-auto rounded-md border border-border">
        <table className="w-full border-collapse text-xs">
          <thead className="sticky top-0 bg-muted text-left text-muted-foreground"><tr><th className="px-2 py-1 font-medium">#</th><th className="px-2 py-1 font-medium">{t("시각")}</th><th className="px-2 py-1 font-medium">{t("방향")}</th><th className="px-2 py-1 text-right font-medium">{t("길이")}</th><th className="px-2 py-1 text-right font-medium">Payload</th></tr></thead>
          <tbody>
            {conversation.packets.map((candidate: ExplorerPacket) => {
              const fromClient = candidate.source_ip === conversation.clientIp && candidate.source_port === conversation.clientPort;
              return (
                <tr key={candidate.index} onClick={() => setChosen(candidate.index === chosen ? undefined : candidate.index)} className={cn("cursor-pointer border-t border-border font-mono hover:bg-accent/40", candidate.index === chosen && "bg-accent")}>
                  <td className="px-2 py-1 tabular-nums text-muted-foreground">{candidate.index}</td>
                  <td className="px-2 py-1 tabular-nums text-muted-foreground">{candidate.timestamp != null ? `+${formatDuration(Math.max(candidate.timestamp - origin, 0))}` : "—"}</td>
                  <td className="px-2 py-1">{fromClient ? t("클라이언트 → 서버") : t("서버 → 클라이언트")}</td>
                  <td className="px-2 py-1 text-right tabular-nums">{candidate.length}</td>
                  <td className="px-2 py-1 text-right tabular-nums">{candidate.payload_bytes || "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {dump && (
        <div className="max-h-56 overflow-auto rounded-md border border-border bg-muted/30 p-2 font-mono text-xs leading-5">
          {dump.rows.map((row) => <div key={row.offset} className="grid grid-cols-[3rem_minmax(0,1fr)_9rem] gap-3"><span className="text-muted-foreground">{row.offset}</span><span>{row.hex.join(" ")}</span><span className="text-muted-foreground">{row.ascii}</span></div>)}
          {dump.truncated && <div className="text-muted-foreground">…</div>}
        </div>
      )}
    </div>
  );
}

/**
 * One session open under its row, as Arkime opens a session: what was said (the HTTP requests with their responses, each one opening to its
 * headers and body, a sensitive value marked), the packets behind it with a hex dump, and the stream as it ran. A request the agent made is
 * linked to its step.
 */
export function PacketSession({ conversation, origin, steps, onOpenStep }: { conversation: Conversation; origin: number; steps: Map<string, number>; onOpenStep: (seq: number) => void }) {
  const messages = useMemo(() => followStream(conversation), [conversation]);
  const exchanges = useMemo(() => buildExchanges(messages), [messages]);
  const [tab, setTab] = useState<Tab>(exchanges.length > 0 ? "messages" : "packets");
  return (
    <div className="flex flex-col gap-3 bg-muted/20 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Segmented size="sm" label={t("세션 보기")} value={tab} onChange={setTab} options={[{ value: "messages", label: t("메시지"), count: exchanges.length }, { value: "packets", label: t("패킷"), count: conversation.packets.length }, { value: "stream", label: t("스트림") }]} />
        <span className="text-xs text-muted-foreground">↑ {formatBytes(conversation.clientBytes)} · ↓ {formatBytes(conversation.serverBytes)}</span>
      </div>
      {tab === "messages" && (exchanges.length === 0 ? <p className="m-0 py-6 text-center text-sm text-muted-foreground">{t("이 세션에는 평문 메시지가 없습니다.")}</p> : <div className="flex flex-col gap-2">{exchanges.map((exchange) => <ExchangeRow key={exchange.id} exchange={exchange} origin={origin} step={steps.get(exchange.id)} onOpenStep={onOpenStep} />)}</div>)}
      {tab === "packets" && <Packets conversation={conversation} origin={origin} />}
      {tab === "stream" && (messages.length === 0 ? <p className="m-0 py-6 text-center text-sm text-muted-foreground">{t("이 세션에는 평문 메시지가 없습니다.")}</p> : <div className="flex flex-col gap-2">{messages.map((message) => <div key={message.packet.index} className="flex flex-col gap-1"><span className="font-mono text-xs text-muted-foreground">#{message.packet.index} · {message.fromClient ? t("클라이언트 → 서버") : t("서버 → 클라이언트")}</span><Pre tone={message.fromClient ? "request" : "response"}>{message.packet.payload_text ?? ""}</Pre></div>)}</div>)}
    </div>
  );
}
