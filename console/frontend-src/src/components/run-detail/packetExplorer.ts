export type ExplorerPacket = {
  index: number;
  timestamp?: number | null;
  source_ip?: string | null;
  destination_ip?: string | null;
  source_port?: number | null;
  destination_port?: number | null;
  protocol: string;
  length: number;
  payload_bytes: number;
  payload_text?: string | null;
};

type Field = "ip" | "ip.src" | "ip.dst" | "port" | "port.src" | "port.dst" | "protocol" | "length" | "payload" | "frame";
type Operator = "==" | "!=" | ">" | ">=" | "<" | "<=" | "contains";

export type FilterTerm = { field: Field; operator: Operator; value: string; negate: boolean };
export type ParsedFilter = { terms: FilterTerm[]; error?: string };

const FIELDS: Field[] = ["ip.src", "ip.dst", "port.src", "port.dst", "ip", "port", "protocol", "length", "payload", "frame"];
const OPERATORS: Operator[] = ["==", "!=", ">=", "<=", ">", "<", "contains"];

/** Arkime-style expression: `ip == 10.0.0.2 && port.dst == 3000 && payload contains token`. A bare word searches host, port, protocol and payload. */
export function parseFilter(expression: string): ParsedFilter {
  const text = expression.trim();
  if (!text) return { terms: [] };
  const terms: FilterTerm[] = [];
  for (const raw of text.split(/\s*(?:&&|\band\b)\s*/i)) {
    const part = raw.trim();
    if (!part) continue;
    const negate = part.startsWith("!") && !part.startsWith("!=");
    const body = negate ? part.slice(1).trim() : part;
    const field = FIELDS.find((candidate) => body.toLowerCase().startsWith(`${candidate} `) || body.toLowerCase().startsWith(`${candidate}=`) || body.toLowerCase().startsWith(`${candidate}!`) || body.toLowerCase().startsWith(`${candidate}>`) || body.toLowerCase().startsWith(`${candidate}<`));
    if (!field) {
      terms.push({ field: "frame", operator: "contains", value: body.replace(/^"(.*)"$/, "$1"), negate });
      continue;
    }
    const rest = body.slice(field.length).trim();
    const operator = OPERATORS.find((candidate) => rest.toLowerCase().startsWith(candidate));
    if (!operator) return { terms: [], error: `'${field}' 뒤에 연산자(==, !=, >, <, contains)가 필요합니다.` };
    const value = rest.slice(operator.length).trim().replace(/^"(.*)"$/, "$1");
    if (!value) return { terms: [], error: `'${field} ${operator}' 뒤에 값이 필요합니다.` };
    if ((field === "length" || field.startsWith("port")) && !/^\d+$/.test(value)) return { terms: [], error: `'${field}' 값은 숫자여야 합니다.` };
    terms.push({ field, operator, value, negate });
  }
  return { terms };
}

function compare(actual: string | number | null | undefined, operator: Operator, value: string): boolean {
  if (actual == null) return operator === "!=";
  if (typeof actual === "number") {
    const wanted = Number(value);
    switch (operator) {
      case "==": return actual === wanted;
      case "!=": return actual !== wanted;
      case ">": return actual > wanted;
      case ">=": return actual >= wanted;
      case "<": return actual < wanted;
      case "<=": return actual <= wanted;
      default: return String(actual).includes(value);
    }
  }
  const left = actual.toLowerCase();
  const right = value.toLowerCase();
  switch (operator) {
    case "==": return left === right;
    case "!=": return left !== right;
    case "contains": return left.includes(right);
    default: return false;
  }
}

function termMatches(packet: ExplorerPacket, term: FilterTerm): boolean {
  const { operator, value } = term;
  switch (term.field) {
    case "ip.src": return compare(packet.source_ip, operator, value);
    case "ip.dst": return compare(packet.destination_ip, operator, value);
    case "ip": {
      const hits = [compare(packet.source_ip, operator === "!=" ? "==" : operator, value), compare(packet.destination_ip, operator === "!=" ? "==" : operator, value)];
      return operator === "!=" ? !hits.some(Boolean) : hits.some(Boolean);
    }
    case "port.src": return compare(packet.source_port, operator, value);
    case "port.dst": return compare(packet.destination_port, operator, value);
    case "port": {
      const hits = [compare(packet.source_port, operator === "!=" ? "==" : operator, value), compare(packet.destination_port, operator === "!=" ? "==" : operator, value)];
      return operator === "!=" ? !hits.some(Boolean) : hits.some(Boolean);
    }
    case "protocol": return compare(packet.protocol, operator, value);
    case "length": return compare(packet.length, operator, value);
    case "payload": return compare(packet.payload_text ?? "", operator, value);
    case "frame": {
      const haystack = [packet.source_ip, packet.destination_ip, packet.source_port, packet.destination_port, packet.protocol, packet.payload_text].filter((item) => item != null).join(" ").toLowerCase();
      return haystack.includes(value.toLowerCase());
    }
  }
}

export function matchesFilter(packet: ExplorerPacket, terms: FilterTerm[]): boolean {
  return terms.every((term) => termMatches(packet, term) !== term.negate);
}

export type TimelineBucket = { start: number; end: number; packets: number; bytes: number; byProtocol: Record<string, number> };

export function buildTimeline(packets: ExplorerPacket[], bucketCount = 48): { origin: number; span: number; buckets: TimelineBucket[] } | undefined {
  const stamped = packets.filter((packet) => packet.timestamp != null) as (ExplorerPacket & { timestamp: number })[];
  if (stamped.length === 0) return undefined;
  let min = Infinity;
  let max = -Infinity;
  for (const packet of stamped) {
    if (packet.timestamp < min) min = packet.timestamp;
    if (packet.timestamp > max) max = packet.timestamp;
  }
  const span = Math.max(max - min, 1e-6);
  const count = Math.min(bucketCount, Math.max(1, stamped.length));
  const width = span / count;
  const buckets: TimelineBucket[] = Array.from({ length: count }, (_, index) => ({ start: min + index * width, end: min + (index + 1) * width, packets: 0, bytes: 0, byProtocol: {} }));
  for (const packet of stamped) {
    const bucket = buckets[Math.min(count - 1, Math.floor((packet.timestamp - min) / width))];
    bucket.packets += 1;
    bucket.bytes += packet.length;
    bucket.byProtocol[packet.protocol] = (bucket.byProtocol[packet.protocol] ?? 0) + 1;
  }
  return { origin: min, span, buckets };
}

export type HostSummary = { address: string; sentPackets: number; receivedPackets: number; sentBytes: number; receivedBytes: number; ports: number[]; peers: number };

export function summarizeHosts(packets: ExplorerPacket[]): HostSummary[] {
  const hosts = new Map<string, HostSummary & { portSet: Set<number>; peerSet: Set<string> }>();
  const entry = (address: string) => {
    let host = hosts.get(address);
    if (!host) {
      host = { address, sentPackets: 0, receivedPackets: 0, sentBytes: 0, receivedBytes: 0, ports: [], peers: 0, portSet: new Set(), peerSet: new Set() };
      hosts.set(address, host);
    }
    return host;
  };
  for (const packet of packets) {
    if (!packet.source_ip || !packet.destination_ip) continue;
    const source = entry(packet.source_ip);
    const destination = entry(packet.destination_ip);
    source.sentPackets += 1;
    source.sentBytes += packet.length;
    destination.receivedPackets += 1;
    destination.receivedBytes += packet.length;
    source.peerSet.add(packet.destination_ip);
    destination.peerSet.add(packet.source_ip);
    // Only well-known/listening side matters for the port column: record the destination port on the receiver.
    if (packet.destination_port != null) destination.portSet.add(packet.destination_port);
  }
  return [...hosts.values()]
    .map(({ portSet, peerSet, ...host }) => ({ ...host, ports: [...portSet].sort((a, b) => a - b), peers: peerSet.size }))
    .sort((a, b) => b.sentBytes + b.receivedBytes - (a.sentBytes + a.receivedBytes));
}

export type HexRow = { offset: string; hex: string[]; ascii: string };

export function hexDump(text: string, limit = 2048): { rows: HexRow[]; truncated: boolean } {
  const bytes = new TextEncoder().encode(text);
  const shown = bytes.slice(0, limit);
  const rows: HexRow[] = [];
  for (let offset = 0; offset < shown.length; offset += 16) {
    const chunk = shown.slice(offset, offset + 16);
    rows.push({
      offset: offset.toString(16).padStart(4, "0"),
      hex: [...chunk].map((byte) => byte.toString(16).padStart(2, "0")),
      ascii: [...chunk].map((byte) => (byte >= 0x20 && byte < 0x7f ? String.fromCharCode(byte) : ".")).join(""),
    });
  }
  return { rows, truncated: bytes.length > limit };
}

export type ProtocolTone = "tcp" | "udp" | "icmp" | "other";

export const PROTOCOL_BAR: Record<ProtocolTone, string> = {
  tcp: "bg-blue-500",
  udp: "bg-teal-500",
  icmp: "bg-slate-500",
  other: "bg-slate-400",
};

export function protocolTone(protocol: string): ProtocolTone {
  const key = protocol.toUpperCase();
  if (key === "TCP") return "tcp";
  if (key === "UDP") return "udp";
  if (key === "ICMP") return "icmp";
  return "other";
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
}

export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "0 s";
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds.toFixed(2)} s`;
  return `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s`;
}

export function endpoint(address?: string | null, port?: number | null): string {
  if (!address) return "unknown";
  return port == null ? address : `${address}:${port}`;
}

/** Well-known service label for a port, used to make flows readable at a glance. */
export function serviceName(port?: number | null): string | undefined {
  if (port == null) return undefined;
  const known: Record<number, string> = { 20: "ftp-data", 21: "ftp", 22: "ssh", 23: "telnet", 25: "smtp", 53: "dns", 67: "dhcp", 68: "dhcp", 80: "http", 110: "pop3", 123: "ntp", 143: "imap", 161: "snmp", 389: "ldap", 443: "https", 445: "smb", 514: "syslog", 636: "ldaps", 993: "imaps", 1433: "mssql", 3000: "http-alt", 3306: "mysql", 3389: "rdp", 5432: "postgres", 6379: "redis", 8000: "http-alt", 8080: "http-alt", 8443: "https-alt", 9200: "elastic" };
  return known[port];
}
