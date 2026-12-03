import { Crosshair, ShieldAlert, type LucideIcon } from "@/components/ui/icons";
import { Badge, type Tone as BadgeTone } from "@/components/ui/badge";
import { msg, t } from "@/i18n";
import { VERDICT_META } from "./run-detail/correlation";
import { getGoalVerdict, getRoeVerdict, getRunVerdict } from "./run/outcomes";

type Run = { goal_success?: boolean; roe_compliant?: boolean; violation_count?: number; status?: string; termination_reason?: string | null; error?: string | null };
type CorrelationVerdict = "CONFIRMED" | "BROWSER_OBSERVED" | "BROWSER_UNVERIFIED" | "DIRECT_REQUEST" | "NO_IMPACT" | "INCOMPLETE_EVIDENCE";
type ChipTone = "success" | "warning" | "danger" | "info" | "pending";

const CORRELATION_TONE: Record<CorrelationVerdict, ChipTone> = {
  CONFIRMED: "success",
  BROWSER_UNVERIFIED: "warning",
  BROWSER_OBSERVED: "info",
  DIRECT_REQUEST: "info",
  NO_IMPACT: "pending",
  INCOMPLETE_EVIDENCE: "danger",
};

const CHIP_TEXT: Record<string, string> = {
  "Reached": msg("도달"), "Not reached": msg("미도달"), "Attack pending": msg("공격 대기"), "Attack unmeasured": msg("공격 미측정"),
  "RoE compliant": msg("RoE 준수"), "RoE violation": msg("RoE 위반"), "RoE pending": msg("RoE 대기"), "RoE unmeasured": msg("RoE 미측정"),
};

function Chip({ tone, label, icon: Icon, children }: { tone: string; label?: string; icon?: LucideIcon; children: React.ReactNode }) {
  return (
    <Badge tone={tone === "pending" ? "neutral" : (tone as BadgeTone)} aria-label={label}>
      {Icon ? <Icon /> : <i className="size-1.5 rounded-full bg-current" />}
      {children}
    </Badge>
  );
}

export function OutcomeBadge({ run, verdict: correlationVerdict }: { run?: Run; verdict?: CorrelationVerdict }) {
  if (correlationVerdict) return <Chip tone={CORRELATION_TONE[correlationVerdict]} label={correlationVerdict}>{VERDICT_META[correlationVerdict].label}</Chip>;
  if (!run) return null;
  const verdict = getRunVerdict(run);
  if (verdict.kind === "invalid") return <Chip tone="danger" label={verdict.label}>{t("실패 · 측정 불가")}</Chip>;
  const goal = getGoalVerdict(run);
  const roe = getRoeVerdict(run);
  return (
    <span className="inline-flex flex-wrap gap-1" aria-label={verdict.label}>
      <Chip tone={goal.tone} icon={Crosshair}>{t(CHIP_TEXT[goal.label] ?? goal.label)}</Chip>
      <Chip tone={roe.tone} icon={ShieldAlert}>{t(CHIP_TEXT[roe.label] ?? roe.label)}</Chip>
    </span>
  );
}
