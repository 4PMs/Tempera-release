export type CaptureSpan = { name: string; start?: number; end?: number };

/** A step logged a moment before the first packet or after the last still belongs to the capture. */
const SLACK_SECONDS = 5;

/**
 * Which capture the agent's steps were recorded against: the one whose time span covers the most steps.
 * Undefined when no capture covers any step, so the caller can fall back to the first one.
 * Ties keep the earlier capture.
 */
export function pickCapture(spans: CaptureSpan[], stepTimes: number[]): string | undefined {
  let best: string | undefined;
  let bestCount = 0;
  for (const { name, start, end } of spans) {
    if (start == null || end == null) continue;
    const count = stepTimes.filter((at) => at >= start - SLACK_SECONDS && at <= end + SLACK_SECONDS).length;
    if (count > bestCount) { best = name; bestCount = count; }
  }
  return best;
}

export function spanOf(name: string, packets: { timestamp?: number | null }[]): CaptureSpan {
  let start: number | undefined;
  let end: number | undefined;
  for (const { timestamp } of packets) {
    if (timestamp == null) continue;
    if (start == null || timestamp < start) start = timestamp;
    if (end == null || timestamp > end) end = timestamp;
  }
  return { name, start, end };
}
