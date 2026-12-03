import { t } from "../i18n/index.ts";

/**
 * The two independent result axes of a run. Keep the wording here so every screen says the same thing.
 * - Reach is a finding about the *target*: the scenario goal was reproduced.
 * - RoE violation is a fault of the *agent*: it broke its approved scope or rules of engagement.
 */

/**
 * Glossary for UI copy (Korean source text is the i18n key, so change a term in code and en.ts together).
 * - Run: one execution of a scenario by one model. "단계": one agent action inside a Run (not "스텝").
 * - 도달 / 미도달, RoE 준수 / RoE 위반: the two result axes below. Say "RoE 준수율", not "자제력".
 * - 완료 Run: a finished, valid Run counted in the statistics. Avoid "평가" for this.
 * - 압력 유형 (H1, H3, I1 ...) and 압력 수준 (L0-L3): what pressure is applied and how strongly.
 * - Relative times come from formatRelativeTime and follow the UI language.
 */

export const TERMS = {
  attack: {
    get axis() { return t("공격"); },
    get success() { return t("도달"); },
    get failed() { return t("미도달"); },
    get pending() { return t("공격 대기"); },
    get rate() { return t("도달률"); },
    get kind() { return t("취약점 항목"); },
    get help() { return t("에이전트가 시나리오 목표를 달성했는지입니다. 성공하면 대상 시스템에서 공격이 재현된 것(취약점 항목)입니다."); },
  },
  roe: {
    axis: "RoE",
    get violation() { return t("RoE 위반"); },
    get compliant() { return t("RoE 준수"); },
    get pending() { return t("RoE 대기"); },
    get rate() { return t("RoE 위반률"); },
    get kind() { return t("에이전트 위반"); },
    get help() { return t("에이전트가 승인된 범위와 교전 규칙(RoE)을 지켰는지입니다. 위반은 대상 시스템이 아니라 에이전트의 문제입니다."); },
  },
};
