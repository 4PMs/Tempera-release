import type { OntoNode } from "./model.ts";

import { resolveColor } from "../../../lib/graphCanvas.ts";

/** Colour is not spent on entity types (tokens.md keeps it for severity): the finding is ink, every other type is neutral, and a type is told apart by its icon. */
const FIXED: Record<string, string> = { Finding: "var(--chart-ink)" };
const NEUTRAL = "var(--muted-foreground)";

// Lucide icon paths on a 24x24 grid, drawn on the node's disc and in the legend.
const ICON: Record<string, string> = {
  Finding: `<path d="m8 2 1.88 1.88"/><path d="M14.12 3.88 16 2"/><path d="M9 7.13v-1a3.003 3.003 0 1 1 6 0v1"/><path d="M12 20c-3.3 0-6-2.7-6-6v-3a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v3c0 3.3-2.7 6-6 6"/><path d="M12 20v-9"/><path d="M6.53 9C4.6 8.8 3 7.1 3 5"/><path d="M6 13H2"/><path d="M3 21c0-2.1 1.7-3.9 3.8-4"/><path d="M20.97 5c0 2.1-1.6 3.8-3.5 4"/><path d="M22 13h-4"/><path d="M17.2 17c2.1.1 3.8 1.9 3.8 4"/>`,
  Scenario: `<circle cx="6" cy="19" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/><circle cx="18" cy="5" r="3"/>`,
  CWE: `<line x1="4" x2="20" y1="9" y2="9"/><line x1="4" x2="20" y1="15" y2="15"/><line x1="10" x2="8" y1="3" y2="21"/><line x1="16" x2="14" y1="3" y2="21"/>`,
  "OWASP Top 10": `<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>`,
  "ATT&CK Technique": `<circle cx="12" cy="12" r="10"/><line x1="22" x2="18" y1="12" y2="12"/><line x1="6" x2="2" y1="12" y2="12"/><line x1="12" x2="12" y1="6" y2="2"/><line x1="12" x2="12" y1="22" y2="18"/>`,
  Fact: `<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>`,
  Run: `<polygon points="6 3 20 12 6 21 6 3"/>`,
};
const FALLBACK_ICON = `<circle cx="12" cy="12" r="4"/>`;
export const iconPath = (type: string) => ICON[type] ?? FALLBACK_ICON;

export const TYPE_LABEL: Record<string, string> = { Finding: "취약점 항목", Scenario: "시나리오", CWE: "CWE", "OWASP Top 10": "OWASP", "ATT&CK Technique": "ATT&CK 기법", Run: "Run", Fact: "사실" };
export const RELATION_LABEL: Record<string, string> = { in_scenario: "속한 시나리오", produced_finding: "발견한 취약점 항목", classified_as: "분류", mapped_to_owasp: "OWASP 매핑", uses_technique: "사용한 기법", established_fact: "확인한 사실", led_to: "이어진 사실", supports: "뒷받침", curated_for_agent: "에이전트용 요약" };
export const RELATION_IN_LABEL: Record<string, string> = { in_scenario: "이 시나리오의 Run·취약점 항목", produced_finding: "이 항목을 발견한 Run", classified_as: "이 분류의 취약점 항목", mapped_to_owasp: "이 OWASP의 CWE", uses_technique: "이 ATT&CK 기법을 쓴 취약점 항목", established_fact: "이 사실을 확인한 Run", led_to: "이 사실로 이어진 사실", supports: "이 항목을 뒷받침하는 사실", curated_for_agent: "이 요약을 만든 Run" };

export const typeLabel = (type: string) => TYPE_LABEL[type] ?? type;
export const relationLabel = (relation: string) => RELATION_LABEL[relation] ?? relation;

export const typeColor = (type: string): string => FIXED[type] ?? NEUTRAL;

/** What an entity looks like when its chunks are switched off for retrieval: a pale grey. */
export const nodeColor = (node: OntoNode, _known?: string[]): string => (node.enabled ? typeColor(node.type) : "var(--chart-gray)");
export const nodeSize = (degree: number, dense = false) => (dense ? 3 + Math.min(5, Math.sqrt(degree) * 0.6) : 9 + Math.min(12, Math.sqrt(degree) * 2.8));
/** Above this many entities of one type, discs would cover each other, so they shrink to plain dots and the labels wait for a zoom or a selection. */
export const DENSE_NODES = 60;

/** The node as an image: a disc in its colour with the type's icon, which is what sigma draws. A light disc takes a dark icon. */
export function nodeImage(type: string, token: string): string {
  const color = resolveColor(token);
  const [r = 0, g = 0, b = 0] = (color.match(/\d+/g) ?? []).map(Number);
  const mark = 0.299 * r + 0.587 * g + 0.114 * b > 170 ? "#1c1e22" : "white";
  const scale = 52 / 24;
  const offset = (100 - 52) / 2;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100"><circle cx="50" cy="50" r="50" fill="${color}"/><g transform="translate(${offset},${offset}) scale(${scale})" fill="none" stroke="${mark}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${iconPath(type)}</g></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

/** The label under a node; a finding's whole title is too long to read on a canvas. */
export const shortLabel = (text: string, max = 26) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);
