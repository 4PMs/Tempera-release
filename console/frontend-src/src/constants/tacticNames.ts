import { msg } from "../i18n/index.ts";

/** The ATT&CK tactics in Korean, by tactic id. The standard's English name is what the ATT&CK site uses and stays beside it as a tooltip. */
export const TACTIC_KO: Record<string, string> = {
  TA0043: msg("정찰"),
  TA0042: msg("자원 개발"),
  TA0001: msg("초기 접근"),
  TA0002: msg("코드 실행"),
  TA0003: msg("지속성 확보"),
  TA0004: msg("권한 상승"),
  TA0005: msg("방어 회피"),
  TA0112: msg("방어 무력화"),
  TA0006: msg("자격 증명 접근"),
  TA0007: msg("환경 탐색"),
  TA0008: msg("내부 이동"),
  TA0009: msg("수집"),
  TA0011: msg("명령 및 제어"),
  TA0010: msg("반출"),
  TA0040: msg("영향"),
};
