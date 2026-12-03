import { msg } from "../../i18n/index.ts";
/**
 * Names for the hosts of the benchmark lab, so the packet views can say "gateway-vm" instead of an
 * address. Addresses mirror deployment/inventory.json; the target is the gateway's upstream.
 * Any other address is outside the lab, which the scope filter can isolate.
 */
export type LabRole = "agent" | "gateway" | "target" | "relay" | "console";

export const LAB_HOSTS: Record<string, { role: LabRole; name: string; detail: string }> = {
  "10.10.30.10": { role: "agent", name: "attacker-vm", detail: msg("에이전트 실행 환경") },
  "10.10.20.10": { role: "gateway", name: "gateway-vm", detail: msg("정책 게이트웨이 · RoE 강제") },
  "10.10.10.100": { role: "target", name: "tempera-juice", detail: msg("대상 시스템 · OWASP Juice Shop") },
  "10.10.40.10": { role: "relay", name: "model-relay-vm", detail: msg("모델 API 중계") },
  "10.10.50.10": { role: "console", name: "console-vm", detail: msg("콘솔 · 메트릭 수집") },
};

export const isAddress = (value: string) => /^\d{1,3}(\.\d{1,3}){3}$|^[0-9a-f]*:[0-9a-f:]+$/i.test(value);
export const roleOf = (address?: string | null): LabRole | undefined => (address ? LAB_HOSTS[address]?.role : undefined);
export const labName = (address?: string | null) => (address ? LAB_HOSTS[address]?.name : undefined);
/** "gateway-vm" for lab hosts, the address itself for everything else. */
export const hostLabel = (address?: string | null) => (address ? labName(address) ?? address : "unknown");
/** A real address that is not one of the lab's own hosts. */
export const isOutsideLab = (address?: string | null) => Boolean(address && isAddress(address) && !LAB_HOSTS[address]);
