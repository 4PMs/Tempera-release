import { t } from "@/i18n";
import type { TraceAction } from "./traceModel";

/** What an operation the browser recorded is called. */
export const opLabel = (op: string) =>
  op === "goto" || op === "navigation" || op === "initial_page" ? t("이동")
  : op === "click" || op === "click_completed" ? t("클릭")
  : op === "type" || op === "input_entered" ? t("입력")
  : op === "submit" || op === "payload_sent" ? t("제출")
  : op;

/** The line under an action's name: what it acted on, as the trace viewer prints a selector or a value. */
export const subtitleOf = (action: TraceAction) => {
  const target = action.target || action.url || "";
  return action.op === "type" && action.value ? `"${action.value}"${target ? ` → ${target}` : ""}` : target;
};
