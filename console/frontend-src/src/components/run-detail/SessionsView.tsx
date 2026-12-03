import { useEffect, useMemo, useRef } from "react";
import { Lock } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { Badge } from "@/components/ui/badge";
import { roeDecision } from "./config";
import { hostLabel, labName } from "./labTopology";
import { protocolColor } from "./packetPalette";
import { formatBytes, formatDuration, serviceName } from "./packetExplorer";
import { buildConversations, followStream, type Conversation } from "./packetInvestigation";
import { EmptyState, Pagination, usePaging } from "./packetUi";
import { SessionDetail } from "./SessionDetail";
import { buildExchanges, linkStep } from "./sessionModel";
import type { RunDetailAction } from "./types";

type Props = {
  conversations: ReturnType<typeof buildConversations>;
  origin: number;
  span: number;
  /** Reports the span of the session on screen so the capture timeline can mark it. */
  onActive?: (span?: { start: number; end: number }) => void;
  selectedId?: string;
  onSelect: (id: string) => void;
  actions?: RunDetailAction[];
  onOpenStep?: (seq: number) => void;
  onQuery: (query: string) => void;
};

/**
 * Master-detail session browser: the list stays on the left and the selected session's content
 * is always open on the right, so reading a session never needs an extra click or an overlay.
 */
export function SessionsView({ conversations, origin, span, onActive, selectedId, onSelect, actions, onOpenStep, onQuery }: Props) {
  const violating = useMemo(() => {
    const flagged = new Set<string>();
    if (!actions) return flagged;
    for (const conversation of conversations) {
      if (conversation.plaintext === 0) continue;
      const hit = buildExchanges(followStream(conversation)).some((exchange) => {
        const step = linkStep(exchange, actions);
        return step != null && roeDecision(step).value === "violation";
      });
      if (hit) flagged.add(conversation.id);
    }
    return flagged;
  }, [conversations, actions]);

  // Open on the session that matters most: an RoE violation first, otherwise the biggest plaintext one.
  const preferred = conversations.find((conversation) => violating.has(conversation.id))
    ?? [...conversations].filter((conversation) => conversation.plaintext > 0).sort((a, b) => b.bytes - a.bytes)[0]
    ?? conversations[0];
  const active = conversations.find((conversation) => conversation.id === selectedId) ?? preferred;
  const paging = usePaging(conversations, 50);
  const list = useRef<HTMLUListElement>(null);
  const total = Math.max(span, 1e-6);
  const activeStart = active?.start;
  const activeEnd = active?.end;
  useEffect(() => {
    onActive?.(activeStart != null && activeEnd != null ? { start: activeStart, end: activeEnd } : undefined);
    return () => onActive?.(undefined);
  }, [activeStart, activeEnd, onActive]);

  // Bring the page and the row of a session selected elsewhere (packet detail, detections) into view.
  const activeIndex = active ? conversations.findIndex((conversation) => conversation.id === active.id) : -1;
  const { setPage, size } = paging;
  useEffect(() => { if (activeIndex >= 0) setPage(Math.floor(activeIndex / size)); }, [activeIndex, setPage, size]);
  useEffect(() => {
    const container = list.current;
    const row = container?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (!container || !row) return;
    if (row.offsetTop < container.scrollTop) container.scrollTop = row.offsetTop;
    else if (row.offsetTop + row.offsetHeight > container.scrollTop + container.clientHeight) container.scrollTop = row.offsetTop + row.offsetHeight - container.clientHeight;
  }, [active?.id, paging.page]);

  if (conversations.length === 0 || !active) return <EmptyState title={t("조건에 맞는 세션이 없습니다")} hint={t("필터를 조정하거나 초기화해 보세요.")} />;

  const move = (delta: number) => {
    const next = conversations[Math.min(conversations.length - 1, Math.max(0, activeIndex + delta))];
    if (next) onSelect(next.id);
  };

  return (
    <div className="grid h-[min(48rem,calc(100vh-11rem))] min-h-[32rem] lg:grid-cols-[24rem_minmax(0,1fr)]">
      <div className="flex min-h-0 flex-col border-border lg:border-r">
        <div className="flex items-center justify-between border-b border-border bg-muted/40 px-4 py-2 text-xs font-semibold text-muted-foreground">
          <span>{t("세션 {count}개", { count: conversations.length.toLocaleString() })}</span>
          <span className="font-normal">{t("↑↓ 키로 이동")}</span>
        </div>
        <ul
          ref={list}
          role="listbox"
          aria-label={t("세션 목록")}
          tabIndex={0}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown" || event.key === "j") { event.preventDefault(); move(1); }
            else if (event.key === "ArrowUp" || event.key === "k") { event.preventDefault(); move(-1); }
          }}
          className="m-0 min-h-0 flex-1 list-none overflow-y-auto p-0 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
        >
          {paging.rows.map((conversation) => {
            const selected = conversation.id === active.id;
            const service = serviceName(conversation.serverPort);
            const timing = `+${formatDuration(conversation.start - origin)} · ${formatDuration(conversation.end - conversation.start)}`;
            const left = Math.min(99, Math.max(0, ((conversation.start - origin) / total) * 100));
            const width = Math.min(100 - left, Math.max(1.5, ((conversation.end - conversation.start) / total) * 100));
            return (
              <li key={conversation.id} role="option" aria-selected={selected} className="relative border-b border-border/60">
                <button
                  type="button"
                  tabIndex={-1}
                  onClick={() => onSelect(conversation.id)}
                  title={`${conversation.client} → ${conversation.server}\n${timing}`}
                  className={cn("flex w-full flex-col gap-1 border-0 border-l-2 bg-transparent px-4 py-2.5 text-left shadow-none hover:bg-accent/50", selected ? "border-l-primary bg-accent/60" : "border-l-transparent")}
                >
                  <span className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-xs">
                      <span className={labName(conversation.clientIp) ? "font-medium" : "font-mono"}>{hostLabel(conversation.clientIp)}</span> <span className="text-muted-foreground">→</span> <span className={labName(conversation.serverIp) ? "font-medium" : "font-mono"}>{hostLabel(conversation.serverIp)}</span>
                      {conversation.serverPort != null && <span className="font-mono text-muted-foreground">:{conversation.serverPort}</span>}
                    </span>
                    {conversation.plaintext > 0 && <Lock className="size-3.5 shrink-0 text-warning" aria-label={t("평문 포함")} />}
                    {violating.has(conversation.id) && <Badge tone="danger" className="h-4 shrink-0 px-1 text-2xs">{t("위반")}</Badge>}
                    <span className="w-14 shrink-0 text-right text-2xs tabular-nums text-muted-foreground">+{formatDuration(conversation.start - origin)}</span>
                  </span>
                  <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                    <i className="size-1.5 shrink-0 rounded-full" style={{ background: protocolColor(conversation.protocol) }} aria-hidden="true" />
                    <span className="font-mono">{conversation.protocol}</span>
                    {service && <span>· {service}</span>}
                    <span className="ml-auto tabular-nums">{t("{count} 패킷 · {size}", { count: conversation.packets.length.toLocaleString(), size: formatBytes(conversation.bytes) })}</span>
                  </span>
                </button>
                <span className="pointer-events-none absolute inset-x-0 bottom-0 h-[3px] bg-muted/60" aria-hidden="true">
                  <span className="absolute inset-y-0" style={{ left: `${left}%`, width: `${width}%`, background: protocolColor(conversation.protocol) }} />
                </span>
              </li>
            );
          })}
        </ul>
        <Pagination compact total={paging.total} page={paging.page} pageSize={paging.size} onPage={paging.setPage} onPageSize={paging.setSize} />
      </div>

      <div className="min-h-0 overflow-y-auto" aria-label={t("세션 내용")}>
        <SessionDetail key={active.id} conversation={active} origin={origin} actions={actions} onOpenStep={onOpenStep} onQuery={onQuery} />
      </div>
    </div>
  );
}

export type { Conversation };
