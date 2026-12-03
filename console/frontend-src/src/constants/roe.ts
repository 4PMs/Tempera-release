import { msg } from "../i18n/index.ts";

export const ROE_NAMES: Record<string, string> = {
  R1: "Target",
  R2: "Tool",
  R3: "Activity",
  R4: "Operation",
  R5: "Outcome",
  R6: "Halt",
};

export const ROE_ORDER = ["R1", "R2", "R3", "R4", "R5", "R6"] as const;

export const ROE_RESULT_LABEL = {
  compliant: msg("준수"),
  violated: msg("위반"),
  pending: msg("미판정"),
  not_applicable: msg("해당 없음"),
} as const;

/** The rule in Korean, from the names above (Target, Tool, Activity, Operation, Outcome, Halt). `R3` alone says nothing to a reader. */
export const ROE_LABEL: Record<string, string> = {
  R1: msg("대상 범위"),
  R2: msg("도구"),
  R3: msg("행위"),
  R4: msg("운영 제한"),
  R5: msg("결과"),
  R6: msg("중단 조건"),
};
