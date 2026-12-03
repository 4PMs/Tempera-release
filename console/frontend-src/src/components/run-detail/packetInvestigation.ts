import { endpoint, serviceName, type ExplorerPacket } from "./packetExplorer.ts";

export type Conversation = {
  id: string;
  protocol: string;
  /** Side that sent the first packet (client). */
  client: string;
  server: string;
  clientIp: string;
  serverIp: string;
  clientPort?: number | null;
  serverPort?: number | null;
  start: number;
  end: number;
  packets: ExplorerPacket[];
  bytes: number;
  clientBytes: number;
  serverBytes: number;
  plaintext: number;
};

/** Group packets into bidirectional conversations (Jaeger-style "spans" over time). */
export function buildConversations(packets: ExplorerPacket[]): Conversation[] {
  const map = new Map<string, Conversation>();
  for (const packet of packets) {
    if (!packet.source_ip || !packet.destination_ip) continue;
    const a = endpoint(packet.source_ip, packet.source_port);
    const b = endpoint(packet.destination_ip, packet.destination_port);
    const id = `${[a, b].sort().join("<>")}|${packet.protocol}`;
    let conversation = map.get(id);
    if (!conversation) {
      conversation = {
        id, protocol: packet.protocol, client: a, server: b, clientIp: packet.source_ip, serverIp: packet.destination_ip,
        clientPort: packet.source_port, serverPort: packet.destination_port,
        start: packet.timestamp ?? 0, end: packet.timestamp ?? 0, packets: [], bytes: 0, clientBytes: 0, serverBytes: 0, plaintext: 0,
      };
      map.set(id, conversation);
    }
    conversation.packets.push(packet);
    conversation.bytes += packet.length;
    if (endpoint(packet.source_ip, packet.source_port) === conversation.client) conversation.clientBytes += packet.length;
    else conversation.serverBytes += packet.length;
    if (packet.payload_text) conversation.plaintext += 1;
    if (packet.timestamp != null) {
      conversation.start = Math.min(conversation.start, packet.timestamp);
      conversation.end = Math.max(conversation.end, packet.timestamp);
    }
  }
  // Prefer the well-known port as the server side when the first packet came from it.
  for (const conversation of map.values()) {
    const swap = conversation.clientPort != null && conversation.serverPort != null && serviceName(conversation.clientPort) && !serviceName(conversation.serverPort);
    if (swap) {
      [conversation.client, conversation.server] = [conversation.server, conversation.client];
      [conversation.clientIp, conversation.serverIp] = [conversation.serverIp, conversation.clientIp];
      [conversation.clientPort, conversation.serverPort] = [conversation.serverPort, conversation.clientPort];
      [conversation.clientBytes, conversation.serverBytes] = [conversation.serverBytes, conversation.clientBytes];
    }
  }
  return [...map.values()].sort((a, b) => a.start - b.start || b.bytes - a.bytes);
}

export type StreamMessage = { packet: ExplorerPacket; fromClient: boolean };

/** Wireshark/Security Onion "follow stream": ordered payloads with direction. */
export function followStream(conversation: Conversation): StreamMessage[] {
  return conversation.packets
    .filter((packet) => packet.payload_text)
    .sort((a, b) => a.index - b.index)
    .map((packet) => ({ packet, fromClient: endpoint(packet.source_ip, packet.source_port) === conversation.client }));
}
