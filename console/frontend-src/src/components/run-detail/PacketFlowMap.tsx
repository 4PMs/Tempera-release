import "@xyflow/react/dist/style.css";
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import {
  Background, BackgroundVariant, Controls, Handle, Position, ReactFlow, ReactFlowProvider, useReactFlow,
  type Edge, type Node, type NodeChange, type NodeProps,
} from "@xyflow/react";
import { ArrowRight, ChevronRight, Crosshair, Lock, Maximize, Shuffle } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { Segmented } from "@/components/ui/segmented";
import { useColorMode } from "@/components/ui/graph/useColorMode";
import { SortableHead, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatBytes, serviceName } from "./packetExplorer";
import type { PacketFlow } from "./packetFlowGraph";
import type { PacketCapturePacket } from "./types";
import { ActionButton, EmptyState, ProtocolBadge } from "./packetUi";
import { LAB_HOSTS } from "./labTopology";
import { buildMap, edgeWidth, layoutMap, type Connection, type Host, type Metric } from "./packetMap";
import { protocolColor, ROLE_COLOR, ROLE_HINT, ROLE_LABEL, type NodeRole } from "./packetPalette";

/**
 * Connections graph (React Flow, MIT; layered layout by dagre): small circular nodes whose size follows traffic
 * volume, with a linked connection table underneath. Node colour = the host's role in the lab
 * (attacker-vm, gateway-vm, tempera-juice, model-relay-vm, console-vm); hosts outside the lab inventory are
 * grey. Initiators sit on the left and the hosts they reach on the right. Drag a node to move it; "재배치"
 * lays everything out again.
 */

type HostData = { host: Host; r: number; w: number; h: number; state: "idle" | "on" | "dim"; selected: boolean; showLabel: boolean };
type HostNode = Node<HostData, "host">;

const HEIGHT = 440;
const ROLES: NodeRole[] = ["client", "server", "both", "unknown"];

const servicesOf = (ports: Iterable<number>) => [...new Set([...ports].sort((p, q) => p - q).map((port) => serviceName(port) ?? String(port)))];
const describe = (connection: Connection) => connection.items.slice(0, 2).map((item) => `${item.protocol} ${item.port != null ? serviceName(item.port) ?? item.port : ""}`.trim()).join(", ") + (connection.items.length > 2 ? ` +${connection.items.length - 2}` : "");

/** The edge ends meet at the circle's centre (under the circle), so lines read centre to centre. */
const centre = (r: number) => ({ opacity: 0, pointerEvents: "none" as const, width: 1, height: 1, minWidth: 0, minHeight: 0, left: "50%", right: "auto", top: r, bottom: "auto", transform: "translate(-50%, -50%)" });

function HostCircle({ data }: NodeProps<HostNode>) {
  const { host, r, w, h, state, selected, showLabel } = data;
  const lab = LAB_HOSTS[host.id];
  return (
    <div style={{ width: w, height: h, opacity: state === "dim" ? 0.2 : 1 }} className="relative flex flex-col items-center">
      <Handle type="target" position={Position.Left} style={centre(r)} isConnectable={false} />
      <Handle type="source" position={Position.Right} style={centre(r)} isConnectable={false} />
      <div
        role="button"
        aria-label={t("{id} 호스트", { id: host.id })}
        aria-pressed={selected}
        style={{ width: r * 2, height: r * 2, background: ROLE_COLOR[host.role] }}
        className={cn("shrink-0 cursor-pointer rounded-full border-2 border-card", selected && "outline outline-2 outline-offset-[3px] outline-primary")}
      />
      {(showLabel || state === "on" || selected) && (
        <div className="pointer-events-none mt-1 max-w-full rounded bg-card/80 px-1 text-center text-xs leading-tight text-foreground">
          {lab ? <><div className="font-semibold">{lab.name}</div><div className="font-mono text-muted-foreground">{host.id}</div></> : <div className="truncate font-mono">{host.id}</div>}
        </div>
      )}
    </div>
  );
}

const nodeTypes = { host: HostCircle };

type SortKey = "bytes" | "packets";

/** Lab hosts show their name with the address muted next to it; other hosts show the address only. */
function HostName({ address }: { address: string }) {
  const lab = LAB_HOSTS[address];
  return lab ? <span className="inline-flex items-baseline gap-1.5"><span className="font-medium">{lab.name}</span><span className="font-mono text-2xs text-muted-foreground">{address}</span></span> : <span className="font-mono">{address}</span>;
}

type Props = {
  flows: PacketFlow[];
  packets: PacketCapturePacket[];
  selectedHost?: string;
  onSelectHost?: (host?: string) => void;
  onShowPackets: (query: string) => void;
};

export function PacketFlowGraph(props: Props) {
  return (
    <ReactFlowProvider>
      <PacketFlowBody {...props} />
    </ReactFlowProvider>
  );
}

function PacketFlowBody({ flows, packets, selectedHost, onSelectHost, onShowPackets }: Props) {
  const map = useMemo(() => buildMap(flows, packets), [flows, packets]);
  const [metric, setMetric] = useState<Metric>("bytes");
  const [labels, setLabels] = useState(true);
  const [selectedId, setSelectedId] = useState<string>();
  const [hoverEdge, setHoverEdge] = useState<string>();
  const [hoverHost, setHoverHost] = useState<string>();
  const [sort, setSort] = useState<{ key: SortKey; direction: "asc" | "desc" }>({ key: "bytes", direction: "desc" });
  // Where the user dragged a node to (centre point). Cleared by "재배치" and when the data changes.
  const [moved, setMoved] = useState<Map<string, { x: number; y: number }>>(new Map());
  const [layoutRun, setLayoutRun] = useState(0);
  const mode = useColorMode();
  const flow = useReactFlow();

  const focus = hoverHost ?? selectedHost;
  const activeEdge = hoverEdge ?? selectedId;
  const touches = useCallback((connection: Connection, id?: string) => id != null && (connection.client === id || connection.server === id), []);
  const linkPeak = Math.max(1, ...map.connections.map((item) => item[metric]));

  const placed = useMemo(() => layoutMap(map, metric), [map, metric]);
  useEffect(() => { setMoved(new Map()); }, [map]);

  // Fit the whole graph whenever it is laid out again (new data, another size basis, "재배치").
  useEffect(() => {
    if (map.hosts.length === 0) return;
    const timer = window.setTimeout(() => { void flow.fitView({ padding: 0.18, maxZoom: 1.1, duration: 200 }); }, 60);
    return () => window.clearTimeout(timer);
  }, [flow, map, metric, layoutRun]);

  const activeConnection = map.connections.find((connection) => connection.id === activeEdge);
  const nodeState = useCallback((id: string): HostData["state"] => (activeConnection ? (touches(activeConnection, id) ? "on" : "dim") : focus ? (focus === id || map.connections.some((connection) => touches(connection, focus) && touches(connection, id)) ? "on" : "dim") : "idle"), [activeConnection, focus, map.connections, touches]);
  const showLabels = labels && map.hosts.length <= 40;

  const nodes = useMemo<HostNode[]>(() => map.hosts.map((host) => {
    const at = placed.layout.nodes.get(host.id)!;
    const r = placed.radius.get(host.id)!;
    const centreOf = moved.get(host.id);
    // The layout box is the circle plus label room; the circle sits centred at the box's top.
    const position = centreOf ? { x: centreOf.x - at.w / 2, y: centreOf.y - r } : { x: at.x, y: at.y };
    return { id: host.id, type: "host" as const, position, width: at.w, height: at.h, selectable: false, data: { host, r, w: at.w, h: at.h, state: nodeState(host.id), selected: selectedHost === host.id, showLabel: showLabels } };
  }), [map.hosts, placed, moved, nodeState, selectedHost, showLabels]);

  const edges = useMemo<Edge[]>(() => map.connections.map((connection) => {
    const on = connection.id === activeEdge || (activeEdge == null && focus != null && touches(connection, focus));
    const dim = activeEdge != null || focus != null ? !on : false;
    const lead = [...connection.items].sort((x, y) => y.bytes - x.bytes)[0];
    return {
      id: connection.id,
      source: connection.client,
      target: connection.server,
      type: "straight",
      selectable: false,
      focusable: false,
      interactionWidth: 16,
      label: connection.id === activeEdge ? `${describe(connection)} · ${formatBytes(connection.bytes)}` : undefined,
      labelStyle: { fill: "var(--primary)", fontSize: 12, fontWeight: 500 },
      labelBgStyle: { fill: "var(--card)", fillOpacity: 0.9 },
      labelBgPadding: [4, 2] as [number, number],
      style: { stroke: on ? "var(--primary)" : protocolColor(lead.protocol), strokeWidth: edgeWidth(connection[metric], linkPeak), opacity: dim ? 0.12 : 1 },
    };
  }), [map.connections, activeEdge, focus, touches, metric, linkPeak]);

  const onNodesChange = useCallback((changes: NodeChange<HostNode>[]) => {
    const drags = changes.filter((change) => change.type === "position" && change.position);
    if (drags.length === 0) return;
    setMoved((current) => {
      const next = new Map(current);
      for (const change of drags) {
        if (change.type !== "position" || !change.position) continue;
        const at = placed.layout.nodes.get(change.id);
        const r = placed.radius.get(change.id);
        if (at && r != null) next.set(change.id, { x: change.position.x + at.w / 2, y: change.position.y + r });
      }
      return next;
    });
  }, [placed]);

  const pick = useCallback((id: string) => setSelectedId((current) => (current === id ? undefined : id)), []);
  const rows = useMemo(() => map.connections.filter((connection) => (selectedHost ? touches(connection, selectedHost) : true)).sort((a, b) => (sort.direction === "asc" ? 1 : -1) * (a[sort.key] - b[sort.key])), [map.connections, selectedHost, touches, sort]);
  const toggle = (key: SortKey) => setSort((current) => ({ key, direction: current.key === key && current.direction === "desc" ? "asc" : "desc" }));
  const directionOf = (key: SortKey) => (sort.key === key ? sort.direction : null);

  if (map.hosts.length === 0) return <EmptyState title={t("표시할 통신 경로가 없습니다")} hint={t("필터를 조정하거나 초기화해 보세요.")} />;

  const info = map.hosts.find((host) => host.id === (hoverHost ?? selectedHost));

  return (
    <div className="flex flex-col">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border px-4 py-2 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-2">{t("크기 기준")}<Segmented size="sm" label={t("노드 크기 기준")} value={metric} onChange={setMetric} options={[{ value: "bytes", label: t("용량") }, { value: "packets", label: t("패킷") }]} /></span>
        <label className="inline-flex cursor-pointer items-center gap-1.5"><input type="checkbox" checked={labels} onChange={(event) => setLabels(event.target.checked)} />{t("라벨")}</label>
        <span className="ml-auto flex items-center gap-3">
          {ROLES.filter((role) => map.hosts.some((item) => item.role === role)).map((role) => <span key={role} className="inline-flex items-center gap-1.5" title={t(ROLE_HINT[role])}><i className="size-2.5 rounded-full" style={{ background: ROLE_COLOR[role] }} aria-hidden="true" />{t(ROLE_LABEL[role])}</span>)}
          <span className="h-4 w-px bg-border" aria-hidden="true" />
          {(["TCP", "UDP", "ICMP"] as const).filter((name) => map.connections.some((connection) => connection.items.some((item) => item.protocol.toUpperCase() === name))).map((name) => <span key={name} className="inline-flex items-center gap-1.5"><i className="h-0.5 w-4 rounded-full" style={{ background: protocolColor(name) }} aria-hidden="true" />{name}</span>)}
        </span>
        <span className="flex items-center gap-1.5">
          <ActionButton onClick={() => { void flow.fitView({ padding: 0.18, maxZoom: 1.1, duration: 200 }); }}><Maximize className="size-3.5" aria-hidden="true" />{t("맞춤")}</ActionButton>
          <ActionButton onClick={() => { setMoved(new Map()); setLayoutRun((n) => n + 1); }} title={t("옮긴 노드를 되돌려 다시 배치")}><Shuffle className="size-3.5" aria-hidden="true" />{t("재배치")}</ActionButton>
        </span>
      </div>

      <div style={{ height: HEIGHT }} className="relative border-b border-border" role="group" aria-label={t("통신 연결 그래프")}>
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          colorMode={mode}
          onNodesChange={onNodesChange}
          onNodeClick={(_, node) => onSelectHost?.(selectedHost === node.id ? undefined : node.id)}
          onNodeMouseEnter={(_, node) => setHoverHost(node.id)}
          onNodeMouseLeave={() => setHoverHost(undefined)}
          onEdgeClick={(_, edge) => pick(edge.id)}
          onEdgeMouseEnter={(_, edge) => setHoverEdge(edge.id)}
          onEdgeMouseLeave={() => setHoverEdge(undefined)}
          onPaneClick={() => { setSelectedId(undefined); if (selectedHost) onSelectHost?.(undefined); }}
          nodesConnectable={false}
          elementsSelectable={false}
          fitView
          fitViewOptions={{ padding: 0.18, maxZoom: 1.1 }}
          minZoom={0.2}
          maxZoom={3}
          proOptions={{ hideAttribution: true }}
        >
          <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="var(--border)" />
          <Controls showInteractive={false} showFitView={false} />
        </ReactFlow>
        {info && (
          <div className="pointer-events-none absolute bottom-3 left-14 z-10 w-60 rounded-lg border border-border bg-card p-3 text-xs shadow-md">
            <div className="flex items-center gap-2"><i className="size-2.5 shrink-0 rounded-full" style={{ background: ROLE_COLOR[info.role] }} aria-hidden="true" /><b className="truncate text-sm">{LAB_HOSTS[info.id]?.name ?? info.id}</b>{info.plaintext > 0 && <Lock className="ml-auto size-3.5 text-warning" aria-label={t("평문 포함")} />}</div>
            <div className="mt-1 text-muted-foreground">{t(ROLE_LABEL[info.role])} · <span className="font-mono">{info.id}</span>{LAB_HOSTS[info.id] && ` · ${t(LAB_HOSTS[info.id].detail)}`}{info.ports.size > 0 && ` · ${servicesOf(info.ports).slice(0, 4).join(", ")}`}</div>
            <div className="mt-2 grid grid-cols-3 gap-2 tabular-nums"><span><b className="block text-sm">{info.degree}</b>{t("연결")}</span><span><b className="block text-sm">{info.packets.toLocaleString()}</b>{t("패킷")}</span><span><b className="block text-sm">{formatBytes(info.bytes)}</b>{t("용량")}</span></div>
          </div>
        )}
      </div>

      <div className="max-h-80 overflow-auto">
        <Table className="text-xs">
          <TableHeader className="sticky top-0 z-10 bg-card shadow-[0_1px_0_var(--border)]">
            <TableRow>
              <TableHead className="w-8" />
              <TableHead>{t("요청 측")}</TableHead>
              <TableHead>{t("응답 측")}</TableHead>
              <TableHead>{t("서비스")}</TableHead>
              <TableHead>{t("프로토콜")}</TableHead>
              <SortableHead direction={directionOf("packets")} onSort={() => toggle("packets")} className="text-right">{t("패킷")}</SortableHead>
              <SortableHead direction={directionOf("bytes")} onSort={() => toggle("bytes")} className="text-right">{t("용량")}</SortableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((connection) => {
              const open = connection.id === selectedId;
              const lead = connection.items[0];
              const extra = connection.items.length - 1;
              return (
                <Fragment key={connection.id}>
                  <TableRow aria-label={`${connection.client} to ${connection.server}; ${describe(connection)}; ${connection.packets} packets; ${formatBytes(connection.bytes)}`} aria-expanded={open} onClick={() => pick(connection.id)} onMouseEnter={() => setHoverEdge(connection.id)} onMouseLeave={() => setHoverEdge(undefined)} className={cn("cursor-pointer", open && "bg-primary/10 hover:bg-primary/10")}>
                    <TableCell className="py-2 pr-0"><ChevronRight className={cn("size-3.5 text-muted-foreground transition-transform", open && "rotate-90")} aria-hidden="true" /></TableCell>
                    <TableCell className="whitespace-nowrap py-2"><span className="inline-flex items-center gap-1.5"><HostName address={connection.client} />{connection.plaintext > 0 && <Lock className="size-3 text-warning" aria-label={t("평문 Payload 포함")} />}</span></TableCell>
                    <TableCell className="whitespace-nowrap py-2"><span className="inline-flex items-center gap-2"><ArrowRight className="size-3.5 shrink-0 text-primary" aria-hidden="true" /><HostName address={connection.server} /></span></TableCell>
                    <TableCell className="whitespace-nowrap py-2">{lead.port != null ? `${lead.port}${serviceName(lead.port) ? ` · ${serviceName(lead.port)}` : ""}` : "—"}{extra > 0 && <span className="ml-1.5 text-muted-foreground">+{extra}</span>}</TableCell>
                    <TableCell className="py-2"><ProtocolBadge protocol={lead.protocol} /></TableCell>
                    <TableCell className="py-2 text-right tabular-nums">{connection.packets.toLocaleString()}</TableCell>
                    <TableCell className="py-2 text-right tabular-nums">{formatBytes(connection.bytes)}</TableCell>
                  </TableRow>
                  {open && (
                    <tr className="bg-secondary/60">
                      <td />
                      <td colSpan={6} className="px-3 py-2.5">
                        <div className="mb-2 flex flex-wrap items-center gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs">
                          <span className="font-medium text-foreground">Initiator</span>
                          <HostName address={connection.client} />
                          <ArrowRight className="size-3.5 shrink-0 text-primary" aria-label="to" />
                          <span className="font-medium text-foreground">Service endpoint</span>
                          <HostName address={connection.server} />
                          <span className="font-mono text-muted-foreground">{lead.port != null ? `:${lead.port}` : ""}</span>
                          <span className="ml-auto text-muted-foreground">{describe(connection)}</span>
                        </div>
                        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5">
                          {connection.items.map((item) => <span key={`${item.protocol}${item.port}`} className="inline-flex items-center gap-2"><ProtocolBadge protocol={item.protocol} />{item.port ?? "—"}<span className="text-muted-foreground">{t("{count} 패킷 · {size}", { count: item.packets.toLocaleString(), size: formatBytes(item.bytes) })}</span></span>)}
                          <ActionButton className="ml-auto" onClick={(event) => { event.stopPropagation(); onShowPackets(`ip == ${connection.client} && ip == ${connection.server}`); }}><Crosshair className="size-3.5" aria-hidden="true" />{t("패킷 보기")}</ActionButton>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
