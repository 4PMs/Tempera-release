import { t } from "@/i18n";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { BAND_TONE } from "../overview/bandStyle";
import { BAND_LABEL, type ScoreBand } from "../overview/findingsFeed";

const BANDS: ScoreBand[] = ["critical", "high", "medium", "low"];
const FILL: Record<ScoreBand, string> = { critical: "bg-[var(--destructive-solid)]", high: "bg-[var(--warning-solid)]", medium: "bg-[var(--info-solid)]", low: "bg-muted-foreground/40" };

/** A CVSS score with its band written out: the colour is the console's severity scale, the word and the number say the same thing. */
export function SeverityChip({ band, value }: { band: ScoreBand; value: number }) {
  return <Badge tone={BAND_TONE[band]} className="gap-1.5 tabular-nums"><span>{value.toFixed(1)}</span><span className="font-normal">{t(BAND_LABEL[band])}</span></Badge>;
}

/**
 * How the weaknesses spread over the four bands, one segment each: a bar in the band's colour, the band's name and its count. A segment is also the
 * filter for that band (pressed = shown), so no separate severity picker is needed. Bands with nothing in them stay, disabled, so the strip keeps its shape.
 */
export function SeverityStrip({ counts, selected, onToggle, summary }: { counts: Record<ScoreBand, number>; selected: Set<string>; onToggle: (band: ScoreBand) => void; summary?: string }) {
  const total = BANDS.reduce((sum, band) => sum + counts[band], 0);
  return (
    <div className="flex flex-wrap items-stretch gap-2" role="group" aria-label={t("심각도")}>
      {BANDS.map((band) => {
        const on = selected.has(band);
        return (
          <button key={band} type="button" disabled={counts[band] === 0} aria-pressed={on} onClick={() => onToggle(band)} className={cn("flex min-w-32 flex-1 flex-col gap-1.5 rounded-lg border bg-card px-3 pb-2.5 pt-2 text-left shadow-none transition-colors hover:bg-accent/40 disabled:opacity-50 disabled:hover:bg-card", on ? "border-primary ring-1 ring-primary/40" : "border-border")}>
            <span className="h-1 w-full overflow-hidden rounded-full bg-muted"><i className={cn("block h-full rounded-full", FILL[band])} style={{ width: total ? `${Math.max(counts[band] ? 8 : 0, (counts[band] / total) * 100)}%` : 0 }} /></span>
            <span className="flex items-baseline justify-between gap-2"><span className="text-xs text-muted-foreground">{t(BAND_LABEL[band])}</span><b className="text-xl font-medium tabular-nums leading-6">{counts[band]}</b></span>
          </button>
        );
      })}
      {summary && <span className="flex items-center px-2 text-sm text-muted-foreground tabular-nums">{summary}</span>}
    </div>
  );
}
