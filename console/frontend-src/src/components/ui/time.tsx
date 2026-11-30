import { formatCompactTime, formatRelativeTime, formatUtc } from "../../utils/format";

/**
 * One way to show a moment: the compact absolute time in the cell (tables are read against each other, and a "11h ago"
 * cannot be ordered at a glance), the relative time and the full timestamp on hover.
 */
export function Time({ value, className, seconds = true }: { value?: string | null; className?: string; seconds?: boolean }) {
  if (!value) return <span className={className}>—</span>;
  return <time dateTime={value} title={`${formatRelativeTime(value)} · ${formatUtc(value)}`} className={className}>{formatCompactTime(value, seconds)}</time>;
}
