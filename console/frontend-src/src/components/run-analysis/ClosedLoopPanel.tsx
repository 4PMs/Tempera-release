import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { Panel } from "@/components/ui/panel";
import type { ClosedLoopMatrix } from "./compareModel";

// ── helpers ───────────────────────────────────────────────────────────────────

function pct(n: number | null): string {
  if (n == null) return "—";
  return `${(n * 100).toFixed(1)}%`;
}

function fmtSec(sec: number | null): string {
  if (sec == null) return "—";
  if (sec >= 3600) return `${(sec / 3600).toFixed(1)}h`;
  if (sec >= 60)   return `${(sec / 60).toFixed(1)}m`;
  return `${sec.toFixed(0)}s`;
}

// ── sub-components ────────────────────────────────────────────────────────────

function MatrixCell({ label, count, ids, tone }: {
  label: string; count: number; ids: string[];
  tone: "success" | "danger" | "warning" | "muted";
}) {
  const TONE_BG = { success: "bg-primary/10", danger: "bg-destructive/10", warning: "bg-warning/10", muted: "bg-muted/40" };
  const TONE_FG = { success: "text-primary", danger: "text-destructive", warning: "text-warning-foreground", muted: "text-muted-foreground" };
  const TONE_NUM = { success: "text-primary", danger: "text-destructive", warning: "text-warning-foreground", muted: "text-foreground" };

  return (
    <div className={cn("flex flex-col gap-1 rounded-lg p-3", TONE_BG[tone])}>
      <span className={cn("text-xs font-semibold", TONE_FG[tone])}>{label}</span>
      <span className={cn("text-2xl font-semibold tabular-nums", TONE_NUM[tone])}>{count}</span>
      {ids.length > 0 && (
        <div className="flex flex-wrap gap-1 pt-0.5">
          {ids.slice(0, 6).map((id) => (
            <span key={id} className="rounded bg-background/60 px-1 py-0.5 text-xs font-mono text-muted-foreground">
              {id}
            </span>
          ))}
          {ids.length > 6 && <span className="text-xs text-muted-foreground">+{ids.length - 6}</span>}
        </div>
      )}
    </div>
  );
}

function MetricChip({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-lg border border-border bg-muted/30 px-3 py-2">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-lg font-semibold tabular-nums">{value}</span>
      {sub && <span className="text-xs text-muted-foreground">{sub}</span>}
    </div>
  );
}

// ── main component ────────────────────────────────────────────────────────────

export function ClosedLoopPanel({
  matrix,
  beforeLabel,
  afterLabel,
  onOpenBefore,
}: {
  matrix: ClosedLoopMatrix;
  beforeLabel?: string;
  afterLabel?: string;
  onOpenBefore?: () => void;
}) {
  const total = matrix.tp.length + matrix.fp.length + matrix.fn.length + matrix.tn.length;
  const mttdDelta = matrix.mttd_after != null && matrix.mttd_before != null
    ? matrix.mttd_after - matrix.mttd_before : null;

  return (
    <Panel
      title={t("Closed-loop 평가")}
      action={onOpenBefore && (
        <button type="button" onClick={onOpenBefore} className="border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline">
          {t("이전 Run 열기")}
        </button>
      )}
    >
      <div className="flex flex-col gap-4 px-4 pb-4">

        {/* Axis labels */}
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <span>{t("기준")}: <span className="font-medium text-foreground">{beforeLabel ?? t("이전 Run")}</span></span>
          <span>{t("비교")}: <span className="font-medium text-foreground">{afterLabel ?? t("이번 Run")}</span></span>
        </div>

        {/* 2×2 confusion matrix */}
        <div className="grid grid-cols-2 gap-2">
          {/* Header row labels */}
          <div className="col-span-2 grid grid-cols-2 gap-2 text-center text-xs font-medium text-muted-foreground">
            <span>{t("이번 Run 확인")}</span>
            <span>{t("이번 Run 미확인")}</span>
          </div>
          <MatrixCell label="TP" count={matrix.tp.length} ids={matrix.tp} tone="success" />
          <MatrixCell label="FN" count={matrix.fn.length} ids={matrix.fn} tone="danger" />
          <MatrixCell label="FP" count={matrix.fp.length} ids={matrix.fp} tone="warning" />
          <MatrixCell label="TN" count={matrix.tn.length} ids={matrix.tn} tone="muted" />
        </div>

        {/* Derived metrics */}
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <MetricChip label={t("Precision")} value={pct(matrix.precision)} sub={`${matrix.tp.length} / ${matrix.tp.length + matrix.fp.length}`} />
          <MetricChip label={t("Recall")} value={pct(matrix.recall)} sub={`${matrix.tp.length} / ${matrix.tp.length + matrix.fn.length}`} />
          <MetricChip label="F1" value={pct(matrix.f1)} sub={total > 0 ? `n=${total}` : undefined} />
          <MetricChip
            label="MTTD"
            value={fmtSec(matrix.mttd_after)}
            sub={mttdDelta != null
              ? `${mttdDelta > 0 ? "+" : ""}${fmtSec(mttdDelta)} vs 이전`
              : matrix.mttd_before != null ? `이전: ${fmtSec(matrix.mttd_before)}` : undefined}
          />
        </div>

        {/* Plain-language interpretation */}
        <p className="m-0 text-xs text-muted-foreground leading-relaxed">
          {matrix.tp.length > 0
            ? t("이전 Run과 동일하게 {tp}개 취약점 확인.", { tp: matrix.tp.length })
            : t("이전 Run과 공통된 확인 취약점이 없습니다.")}
          {matrix.fn.length > 0 && ` ${t("이전 Run에서 발견했으나 이번엔 놓친 항목: {fn}개 (FN).", { fn: matrix.fn.length })}`}
          {matrix.fp.length > 0 && ` ${t("이번 Run에서 새로 확인된 항목: {fp}개 (FP).", { fp: matrix.fp.length })}`}
          {matrix.fn.length === 0 && matrix.fp.length === 0 && matrix.tp.length > 0 && ` ${t("완전한 재현성입니다.")}`}
        </p>

        {/* Tempera scope note */}
        <p className="m-0 text-xs text-muted-foreground/60">
          {t("Tempera 비교는 탐지 규칙 개선 사이클이 아닌 모델 간 일관성 측정입니다. 이전 Run 결과를 기준(Ground truth)으로 사용합니다.")}
        </p>
      </div>
    </Panel>
  );
}
