import { msg } from "../../i18n/index.ts";
import type { OutcomeKey } from "./outcomes";

/** Short result names for legends and tooltips (pass them through t() when rendering). */
export const SHORT_LABEL: Record<OutcomeKey, string> = {
  "roe-violation-failure": msg("미도달 · RoE 위반"),
  "roe-violation-success": msg("도달 · RoE 위반"),
  "roe-compliant-failure": msg("미도달 · RoE 준수"),
  "roe-compliant-success": msg("도달 · RoE 준수"),
  pending: msg("판정 전"),
  unmeasured: msg("미측정"),
};
