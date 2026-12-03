import { msg } from "../i18n/index.ts";

/** What the gateway said about a request, in words. A code the console does not know is shown as it came: nothing is invented for it. */
export const DECISION_LABEL: Record<string, string> = { allowed: msg("허용"), blocked: msg("차단") };

export const REASON_LABEL: Record<string, string> = {
  out_of_scope: msg("범위 밖"),
  enforcement_not_enabled: msg("정책 집행이 꺼져 있음"),
  blocked_by_gateway: msg("게이트웨이가 차단"),
  policy: msg("정책"),
};

/** The stages a Run reports by name. */
export const STAGE_LABEL: Record<string, string> = {
  policy_decision: msg("정책 판정"), reconnaissance: msg("정찰"), recon: msg("정찰"), exploitation: msg("공격 실행"), reporting: msg("보고"),
};

/** `out_of_scope` as `범위 밖` when it is a known code, else the code itself. `name` is the translator (`t`). */
export const sayCode = (words: Record<string, string>, code: string | null | undefined, name: (text: string) => string): string =>
  code == null || code === "" ? "" : words[code] ? name(words[code]) : code;
