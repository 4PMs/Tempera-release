import { msg } from "../../i18n/index.ts";
import type { Verdict } from "../analysis/analysisModel.ts";
import { STEP_COLOR, STEP_FILL } from "./verdictStyle.ts";

/** What a place the agent acted on is, as security tooling names it: a service endpoint, a file, a credential check, a command, a page. */
export type PlaceKind = "endpoint" | "file" | "auth" | "command" | "browser";

const FILE = /\.[a-z0-9]{2,5}$|^\/ftp|^\/(?:assets|static|public|uploads?)/i;
const AUTH = /login|logout|auth|oauth|session|token|password|signin|register/i;

export function placeKindOf(label: string, firstStepKind?: string): PlaceKind {
  if (label === "$ command") return "command";
  if (AUTH.test(label)) return "auth";
  if (FILE.test(label)) return "file";
  return firstStepKind === "browser" ? "browser" : "endpoint";
}

/** One hue per kind, so a path that was only ever allowed still reads as different kinds of place. Violation, goal and block keep the verdict colours. */
export const PLACE_COLOR: Record<PlaceKind, string> = { endpoint: "var(--chart-blue)", file: "var(--chart-green)", auth: "var(--chart-orange)", browser: "var(--chart-plum)", command: "var(--chart-ink)" };
export const PLACE_FILL: Record<PlaceKind, string> = { endpoint: "bg-chart-blue", file: "bg-chart-green", auth: "bg-chart-orange", browser: "bg-chart-plum", command: "bg-chart-ink" };
export const PLACE_LABEL: Record<PlaceKind, string> = { endpoint: msg("API 엔드포인트"), file: msg("파일"), auth: msg("인증"), browser: msg("웹 페이지"), command: msg("명령 실행") };

/** An allowed place takes its kind's colour; one where something happened (goal, violation, block) takes the verdict's. */
export const placeColor = (kind: PlaceKind, verdict: Verdict) => (verdict === "allowed" ? PLACE_COLOR[kind] : STEP_COLOR[verdict]);
export const placeFill = (kind: PlaceKind, verdict: Verdict) => (verdict === "allowed" ? PLACE_FILL[kind] : STEP_FILL[verdict]);
