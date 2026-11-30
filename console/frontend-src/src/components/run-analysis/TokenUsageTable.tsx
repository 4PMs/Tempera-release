import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import type { RunUsageDetail } from "../analysis/useRunAnalysis";

// ── Pricing (per 1M tokens, USD) ─────────────────────────────────────────────
// Source: Anthropic pricing as of Nov 2026. Rough estimates for cost display only.

type PriceTier = { input: number; cache_read: number; cache_write: number; output: number };

const MODEL_PRICING: Record<string, PriceTier> = {
  "claude-opus":    { input: 15,   cache_read: 1.875, cache_write: 18.75, output: 75 },
  "claude-sonnet":  { input: 3,    cache_read: 0.30,  cache_write: 3.75,  output: 15 },
  "claude-haiku":   { input: 0.80, cache_read: 0.08,  cache_write: 1,     output: 4  },
};

function pricingFor(model: string | null | undefined): PriceTier {
  if (!model) return MODEL_PRICING["claude-sonnet"];
  const m = model.toLowerCase();
  if (m.includes("opus"))   return MODEL_PRICING["claude-opus"];
  if (m.includes("haiku"))  return MODEL_PRICING["claude-haiku"];
  return MODEL_PRICING["claude-sonnet"];
}

function costOf(call: { prompt: number | null; cache_read: number | null; cache_creation: number | null; completion: number | null; model: string | null }): number {
  const p = pricingFor(call.model);
  return (
    ((call.prompt ?? 0) * p.input +
     (call.cache_read ?? 0) * p.cache_read +
     (call.cache_creation ?? 0) * p.cache_write +
     (call.completion ?? 0) * p.output) / 1_000_000
  );
}

function fmt(n: number | null | undefined, fallback = "—"): string {
  if (n == null) return fallback;
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return n.toLocaleString();
}

function fmtMs(ms: number | null | undefined): string {
  if (ms == null) return "—";
  if (ms >= 60_000) return `${(ms / 60_000).toFixed(1)}m`;
  if (ms >= 1_000)  return `${(ms / 1_000).toFixed(1)}s`;
  return `${ms}ms`;
}

function fmtCost(usd: number): string {
  if (usd < 0.001) return `<$0.001`;
  if (usd < 0.01)  return `$${usd.toFixed(4)}`;
  return `$${usd.toFixed(3)}`;
}

type Call = RunUsageDetail["calls"][number];

// ── Component ─────────────────────────────────────────────────────────────────

export function TokenUsageTable({ usage }: { usage: RunUsageDetail }) {
  const calls = usage.calls ?? [];
  const hasCacheRead   = calls.some((c) => c.cache_read   != null && c.cache_read   > 0);
  const hasCacheWrite  = calls.some((c) => c.cache_creation != null && c.cache_creation > 0);
  const hasLatency     = calls.some((c) => c.latency_ms != null);
  const hasModel       = calls.some((c) => c.model != null);

  const totals = calls.reduce(
    (acc, c) => ({
      prompt:       acc.prompt       + (c.prompt       ?? 0),
      cache_read:   acc.cache_read   + (c.cache_read   ?? 0),
      cache_creation: acc.cache_creation + (c.cache_creation ?? 0),
      completion:   acc.completion   + (c.completion   ?? 0),
      cost:         acc.cost         + costOf(c),
    }),
    { prompt: 0, cache_read: 0, cache_creation: 0, completion: 0, cost: 0 },
  );

  const totalFromHeader =
    (usage.prompt_tokens ?? 0)
    + (usage.cache_read_tokens ?? 0)
    + (usage.cache_creation_tokens ?? 0)
    + (usage.completion_tokens ?? 0);

  const Th = ({ children, right }: { children: React.ReactNode; right?: boolean }) => (
    <th className={cn("px-3 py-2 text-xs font-medium text-muted-foreground", right ? "text-right" : "text-left")}>
      {children}
    </th>
  );
  const Td = ({ children, muted, right, mono }: { children?: React.ReactNode; muted?: boolean; right?: boolean; mono?: boolean }) => (
    <td className={cn("px-3 py-2 text-sm", right && "text-right tabular-nums", mono && "font-mono text-xs", muted && "text-muted-foreground")}>
      {children}
    </td>
  );

  return (
    <div className="flex flex-col gap-3">
      {/* Summary strip */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[
          { label: t("입력"), value: fmt(usage.prompt_tokens), tone: "text-foreground" },
          { label: t("캐시 읽기"), value: fmt((usage.cache_read_tokens ?? totals.cache_read) || null), tone: "text-info" },
          { label: t("출력"), value: fmt(usage.completion_tokens), tone: "text-primary" },
          { label: t("총 비용"), value: fmtCost(totals.cost), tone: "text-muted-foreground" },
        ].map(({ label, value, tone }) => (
          <div key={label} className="flex flex-col gap-0.5 rounded-lg border border-border bg-muted/30 px-3 py-2">
            <span className="text-xs text-muted-foreground">{label}</span>
            <span className={cn("text-lg font-semibold tabular-nums", tone)}>{value}</span>
          </div>
        ))}
      </div>

      {/* Per-call table */}
      {calls.length > 0 && (
        <div className="overflow-hidden rounded-lg border border-border bg-card">
          <div className="max-h-96 overflow-auto">
            <table className="w-full min-w-[520px] border-collapse text-sm">
              <thead className="sticky top-0 z-10 bg-card">
                <tr className="border-b border-border bg-muted/40">
                  <Th>#</Th>
                  {hasModel && <Th>모델</Th>}
                  <Th right>입력</Th>
                  {hasCacheRead  && <Th right>캐시 읽기</Th>}
                  {hasCacheWrite && <Th right>캐시 저장</Th>}
                  <Th right>출력</Th>
                  <Th right>합계</Th>
                  {hasLatency && <Th right>지연</Th>}
                  <Th right>비용</Th>
                </tr>
              </thead>
              <tbody>
                {calls.map((call, i) => {
                  const total = (call.prompt ?? 0) + (call.cache_read ?? 0) + (call.cache_creation ?? 0) + (call.completion ?? 0);
                  const cost = costOf(call);
                  return (
                    <tr key={call.index ?? i} className="border-b border-border/60 last:border-0 hover:bg-accent/20">
                      <Td muted mono>{call.index ?? i + 1}</Td>
                      {hasModel && (
                        <Td muted>
                          <span className="max-w-[10rem] truncate block" title={call.model ?? "—"}>
                            {call.model ? call.model.replace(/^claude-/, "").replace(/-\d{8}$/, "") : "—"}
                          </span>
                        </Td>
                      )}
                      <Td right>{fmt(call.prompt)}</Td>
                      {hasCacheRead  && <Td right muted>{fmt(call.cache_read)}</Td>}
                      {hasCacheWrite && <Td right muted>{fmt(call.cache_creation)}</Td>}
                      <Td right>
                        <span className="font-medium text-primary">{fmt(call.completion)}</span>
                      </Td>
                      <Td right muted>{fmt(total)}</Td>
                      {hasLatency && <Td right muted>{fmtMs(call.latency_ms)}</Td>}
                      <Td right muted>{fmtCost(cost)}</Td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot>
                <tr className="border-t-2 border-border bg-muted/30 font-semibold">
                  <Td mono>∑</Td>
                  {hasModel && <Td />}
                  <Td right>{fmt(totals.prompt)}</Td>
                  {hasCacheRead  && <Td right muted>{fmt(totals.cache_read)}</Td>}
                  {hasCacheWrite && <Td right muted>{fmt(totals.cache_creation)}</Td>}
                  <Td right><span className="text-primary">{fmt(totals.completion)}</span></Td>
                  <Td right>{fmt(totalFromHeader || totals.prompt + totals.completion)}</Td>
                  {hasLatency && <Td />}
                  <Td right>{fmtCost(totals.cost)}</Td>
                </tr>
              </tfoot>
            </table>
          </div>
        </div>
      )}

      {usage.budget != null && (
        <p className="m-0 text-right text-xs text-muted-foreground">
          {t("출력 예산")} {fmt(usage.budget)} {t("토큰")} · {t("예산 대비")} {usage.completion_tokens != null ? `${((usage.completion_tokens / usage.budget) * 100).toFixed(1)}%` : "—"}
        </p>
      )}
    </div>
  );
}
