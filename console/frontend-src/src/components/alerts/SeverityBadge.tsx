import { t } from "@/i18n";
import { Badge, type Tone } from "@/components/ui/badge";
import { SEVERITY_LABEL } from "../attack/caseMeta";
import type { Severity } from "./alertFeed";

const SEVERITY_TONE: Record<Severity, Tone> = { critical: "danger", high: "warning", low: "info", info: "neutral" };

export function SeverityBadge({ severity }: { severity: Severity }) {
  return <Badge tone={SEVERITY_TONE[severity]}>{t(SEVERITY_LABEL[severity])}</Badge>;
}
