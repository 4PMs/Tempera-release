import { msg } from "../../i18n/index.ts";

/** The columns of the alert table a reader can show or hide. The alert itself (what it is) is always shown. */
export type AlertColumn = "time" | "severity" | "run" | "verdict" | "technique" | "model" | "reviewer" | "status";

export const COLUMN_LABEL: Record<AlertColumn, string> = {
  time: msg("시각"), severity: msg("심각도"), run: msg("Run"), verdict: msg("정오탐"), technique: msg("ATT&CK 기법"), model: msg("모델"), reviewer: msg("처리자"), status: msg("상태"),
};
export const COLUMN_ORDER: AlertColumn[] = ["time", "severity", "run", "verdict", "technique", "model", "reviewer", "status"];
export const DEFAULT_COLUMNS: AlertColumn[] = ["time", "severity", "run", "verdict", "status"];

const KEY = "tempera.alerts.columns";

/** The saved choice, or the default when nothing valid is saved (storage can be blocked or hold something else). */
export function readColumns(): AlertColumn[] {
  try {
    const saved = JSON.parse(window.localStorage.getItem(KEY) ?? "null");
    if (Array.isArray(saved)) {
      const valid = COLUMN_ORDER.filter((column) => saved.includes(column));
      if (valid.length > 0) return valid;
    }
  } catch { /* the default stands */ }
  return DEFAULT_COLUMNS;
}

export function writeColumns(columns: AlertColumn[]): void {
  try { window.localStorage.setItem(KEY, JSON.stringify(columns)); } catch { /* not saved */ }
}

/** The columns with `column` turned on or off, always in table order. */
export const toggleColumn = (columns: AlertColumn[], column: AlertColumn): AlertColumn[] =>
  COLUMN_ORDER.filter((item) => (item === column ? !columns.includes(item) : columns.includes(item)));
