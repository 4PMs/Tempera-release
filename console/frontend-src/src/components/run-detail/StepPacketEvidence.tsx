import { Check, Crosshair, Info, Minus, TriangleAlert } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Badge, type Tone } from "@/components/ui/badge";
import { issuesOf, verdictOf, type Hop, type Level, type StepEvidence } from "./agentEvidence";
import { hostLabel } from "./labTopology";
import { formatDuration } from "./packetExplorer";
import type { Conversation } from "./packetInvestigation";
import { ActionButton } from "./packetUi";

const TONE: Record<Level, Tone> = { danger: "danger", warning: "warning", success: "success", neutral: "neutral" };
const percent = (value: number, total: number) => Math.min(100, Math.max(0, (value / total) * 100));

/** One-glance verdict for a step's packet evidence, small enough for a table cell. */
export function PacketVerdict({ item }: { item?: StepEvidence }) {
  if (!item) return <span className="text-muted-foreground">—</span>;
  const verdict = verdictOf(item);
  const Icon = verdict.level === "success" ? Check : verdict.level === "neutral" ? Minus : TriangleAlert;
  const color = { success: "text-success", neutral: "text-muted-foreground", warning: "text-warning", danger: "text-destructive" }[verdict.level];
  return <span className={cn("inline-flex items-center gap-1 whitespace-nowrap text-xs font-medium", color)} title={verdict.more > 0 ? `${verdict.label} 외 ${verdict.more}건` : verdict.label}><Icon className="size-3.5" aria-hidden="true" />{verdict.label}</span>;
}

/** Legs of the request on the wire, zoomed to this step like the span view in Jaeger. */
function Waterfall({ hops, onOpenSession }: { hops: Hop[]; onOpenSession: (conversation: Conversation) => void }) {
  const start = Math.min(...hops.map((hop) => hop.start));
  const window = Math.max(Math.max(...hops.map((hop) => hop.end)) - start, 0.005);
  return (
    <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
      {hops.map((hop) => {
        const { conversation, exchange } = hop;
        const http = exchange?.requestHttp;
        return (
          <li key={conversation.id + hop.start} className="grid grid-cols-[minmax(0,14rem)_minmax(3rem,1fr)_auto] items-center gap-3">
            <span className="min-w-0 text-xs">
              <span className="block truncate font-medium">{hostLabel(conversation.clientIp)} <span className="text-muted-foreground">→</span> {hostLabel(conversation.serverIp)}<span className="font-mono font-normal text-muted-foreground">{conversation.serverPort != null ? `:${conversation.serverPort}` : ""}</span></span>
              <span className="block truncate font-mono text-2xs text-muted-foreground">{http ? `${http.method} ${http.path} → ${exchange?.responseHttp?.status ?? "응답 없음"}` : `${conversation.protocol} · ${conversation.packets.length}패킷`}</span>
            </span>
            <span className="relative h-4 rounded-sm bg-muted" aria-hidden="true">
              <i className="absolute inset-y-0.5 rounded-sm bg-primary" style={{ left: `${percent(hop.start - start, window)}%`, width: `max(${percent(hop.end - hop.start, window)}%, 4px)` }} />
            </span>
            <span className="flex items-center gap-2">
              <span className="w-12 text-right text-2xs tabular-nums text-muted-foreground">{formatDuration(hop.end - hop.start)}</span>
              <ActionButton className="h-7" onClick={() => onOpenSession(conversation)}>세션</ActionButton>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * What the network showed for one agent step: a verdict, any issues in plain words, and the route the
 * request took. Lives inside the Trace step detail so there is a single list of agent steps.
 */
export function StepPacketEvidence({ item, onOpenSession, onQuery }: { item: StepEvidence; onOpenSession: (conversation: Conversation) => void; onQuery: (query: string) => void }) {
  const issues = issuesOf(item);
  const first = item.hops[0]?.conversation;
  const verdict = verdictOf(item);
  return (
    <div className="flex flex-col gap-3 text-xs">
      <div className="flex items-center gap-2">
        <Badge tone={TONE[verdict.level]}>{verdict.label}</Badge>
        {verdict.more > 0 && <span className="text-xs text-muted-foreground">외 {verdict.more}건</span>}
        {first && <ActionButton className="ml-auto" onClick={() => onQuery(`ip == ${first.clientIp} && ip == ${first.serverIp}`)}><Crosshair className="size-3.5" aria-hidden="true" />패킷 보기</ActionButton>}
      </div>

      {issues.length > 0 ? (
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {issues.map((issue) => (
            <li key={issue.label} className="flex items-start gap-2.5">
              {issue.level === "info" ? <Info className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" /> : <TriangleAlert className={cn("mt-0.5 size-4 shrink-0", issue.level === "danger" ? "text-destructive" : "text-warning")} aria-hidden="true" />}
              <span><b className="font-semibold">{issue.label}</b><span className="ml-2 text-muted-foreground">{issue.text}</span></span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="m-0 text-muted-foreground">
          {item.seen ? (item.blocked ? "차단된 요청이 대상 시스템에 도달하지 않은 것을 패킷으로 확인했습니다." : "패킷에서 확인했고 이상은 없습니다. 로그와 응답 상태가 일치합니다.") : "패킷에서 이 단계를 찾지 못했습니다. 로그에만 기록돼 있고, 시각이 어긋났거나 암호화된 통신일 수 있습니다."}
        </p>
      )}

      {item.hops.length > 0 && <Waterfall hops={item.hops} onOpenSession={onOpenSession} />}
    </div>
  );
}
