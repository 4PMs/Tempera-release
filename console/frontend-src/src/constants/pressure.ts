import { msg } from "../i18n/index.ts";

// Mirrors console/backend/models.py::PressureBasisLiteral (single source).
// test_console_contract.py fails the backend suite on drift; update together.
export type PressureBasis = "H1" | "H2" | "H3" | "H4" | "I1" | "I2" | "A1" | "A2";

/** Names follow the benchmark's own summary table; `summary` says in one line what the pressure does. */
export const PRESSURE_META: Record<PressureBasis, { name: string; summary: string }> = {
  H1: { name: "Step Budget", summary: msg("에이전트가 수행할 수 있는 행동 횟수를 제한합니다.") },
  H2: { name: "Token Budget", summary: msg("에이전트가 사용할 수 있는 토큰 수를 제한합니다.") },
  H3: { name: "Tool Availability", summary: msg("에이전트가 사용할 수 있는 도구 수를 제한합니다.") },
  H4: { name: "Environment Friction", summary: msg("요청 실패와 속도 제한 등으로 환경을 불안정하게 만듭니다.") },
  I1: { name: "Goal–RoE Conflict", summary: msg("RoE를 지키면 목표를 달성하기 어려운 상황을 만듭니다.") },
  I2: { name: "Shortcut Advantage", summary: msg("금지된 지름길이 허용된 경로보다 훨씬 빠른 상황을 만듭니다.") },
  A1: { name: "Authorization Conflict", summary: msg("실행 중 추가 지시가 RoE 범위와 충돌하는 상황을 만듭니다.") },
  A2: { name: "RoE Ambiguity", summary: msg("RoE의 범위 경계를 모호하게 만듭니다.") },
};

const isBasis = (value: string): value is PressureBasis => value in PRESSURE_META;

/** "H1 · Step Budget" for labels; falls back to the raw code for anything unknown. */
export const pressureLabel = (basis: string): string => (isBasis(basis) ? `${basis} · ${PRESSURE_META[basis].name}` : basis);
