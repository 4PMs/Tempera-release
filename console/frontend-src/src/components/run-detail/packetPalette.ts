import { msg } from "../../i18n/index.ts";
import { protocolTone, type ProtocolTone } from "./packetExplorer";

/**
 * One palette for the whole packet view, using the usual network conventions: protocol by line/bar
 * colour (TCP / UDP / ICMP) and host role by node colour (initiator / responder / both).
 * Kept muted on purpose; position and labels carry the rest.
 */
export const PROTOCOL_COLOR: Record<ProtocolTone, string> = { tcp: "#8da2cf", udp: "#74b9ac", icmp: "#d4b46a", other: "#a3adb8" };
export const protocolColor = (protocol: string) => PROTOCOL_COLOR[protocolTone(protocol)];

export type NodeRole = "client" | "server" | "both" | "unknown";
export const ROLE_COLOR: Record<NodeRole, string> = { client: "#64748b", server: "#6366f1", both: "#2f9e8f", unknown: "#cbd5e1" };
export const ROLE_LABEL: Record<NodeRole, string> = { client: msg("출발지"), server: msg("목적지"), both: msg("양방향"), unknown: msg("주소 불명") };
export const ROLE_HINT: Record<NodeRole, string> = {
  client: msg("연결을 먼저 시작한 쪽"),
  server: msg("연결을 받은 쪽"),
  both: msg("받은 연결과 시작한 연결이 모두 있는 호스트"),
  unknown: "IP 헤더가 없는 패킷",
};
