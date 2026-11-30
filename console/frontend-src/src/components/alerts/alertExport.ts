import type { Alert } from "./alertFeed";

export const EXPORT_COLUMNS = ["alert_id", "time", "severity", "rule", "status", "verdict", "run_id", "step", "scenario", "model", "method", "path", "technique", "handled_by", "case_id"] as const;

/** One alert as the flat record a file holds. Empty values are empty strings, so every row has every column. */
export function alertRecord(alert: Alert): Record<(typeof EXPORT_COLUMNS)[number], string | number> {
  const { event } = alert;
  return {
    alert_id: alert.id, time: event.at ?? "", severity: alert.severity, rule: alert.ruleId, status: alert.status, verdict: alert.verdict ?? "",
    run_id: event.runId, step: event.seq + 1, scenario: event.scenario ?? "", model: event.model ?? "", method: event.method ?? "", path: event.path ?? "",
    technique: event.techniqueId ?? "", handled_by: alert.status === "acknowledged" ? alert.updatedBy ?? "" : "", case_id: alert.caseId ?? "",
  };
}

const cell = (value: string | number): string => {
  const text = String(value);
  // A cell that starts like a formula is read as one by spreadsheets; a leading quote keeps it text.
  const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  return /[",\n\r]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
};

export const alertsToCsv = (alerts: Alert[]): string =>
  [EXPORT_COLUMNS.join(","), ...alerts.map((alert) => { const record = alertRecord(alert); return EXPORT_COLUMNS.map((column) => cell(record[column])).join(","); })].join("\r\n");

export const alertsToJson = (alerts: Alert[]): string => JSON.stringify(alerts.map(alertRecord), null, 2);

/** Hand the text to the browser as a file. The BOM lets Excel read a Korean CSV as UTF-8. */
export function downloadText(filename: string, text: string, mime: string, bom = false): void {
  const url = URL.createObjectURL(new Blob([bom ? "﻿" : "", text], { type: `${mime};charset=utf-8` }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
