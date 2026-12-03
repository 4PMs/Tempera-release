/**
 * A word of warning about a target address that is probably not a machine. An IPv4 ending in .0 is usually the name of a network (the lab's
 * "10.10.10.0" is the target network, not the target-vm at 10.10.10.100), and .255 is the broadcast address. A Run aimed there waits for an answer
 * that never comes, so it sits at "preparing the first step" with nothing recorded. Only a warning: the mask is not known here, and /16 or /23 ranges
 * have valid hosts ending in .0 or .255.
 */
export function addressHint(address: string): "network" | "broadcast" | null {
  const text = address.trim();
  if (!text) return null;
  let host: string;
  try { host = new URL(text.includes("://") ? text : `http://${text}`).hostname; } catch { return null; }
  const parts = host.split(".");
  if (parts.length !== 4 || parts.some((part) => !/^\d{1,3}$/.test(part) || Number(part) > 255)) return null;
  const last = Number(parts[3]);
  return last === 0 ? "network" : last === 255 ? "broadcast" : null;
}
