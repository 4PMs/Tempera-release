import { resolveColor } from "../../../lib/graphCanvas.ts";
import { BAND_ORDER, type Band, type GraphNode, type NodeKind, type RelationKind } from "./model.ts";

export const KIND_LABEL: Record<NodeKind, string> = { environment: "환경", host: "호스트", weakness: "취약점", owasp: "OWASP 분류", technique: "ATT&CK 기법", scenario: "시나리오" };
/** Colour is for severity only (tokens.md): the environment is ink, every other kind is neutral and told apart by its icon. */
export const KIND_COLOR: Record<NodeKind, string> = { environment: "var(--chart-ink)", host: "var(--muted-foreground)", weakness: "var(--muted-foreground)", owasp: "var(--muted-foreground)", technique: "var(--muted-foreground)", scenario: "var(--muted-foreground)" };
export const BAND_COLOR: Record<Band, string> = { critical: "var(--chart-red)", high: "var(--chart-orange)", medium: "var(--chart-blue)", low: "var(--muted-foreground)" };
export const BAND_LABEL: Record<Band, string> = { critical: "치명적", high: "높음", medium: "중간", low: "낮음" };

export { resolveColor };

/** Lines are quiet neutral hairlines: the weakness node carries the severity, the line only says that two things are related. */
export const RELATION_COLOR: Record<RelationKind, string> = { exposes: "var(--muted-foreground)", weak_to: "var(--muted-foreground)", classified_as: "var(--muted-foreground)", tested_by: "var(--muted-foreground)", reached_via: "var(--muted-foreground)" };
export const RELATION_ALPHA: Record<RelationKind, number> = { exposes: 0.5, weak_to: 0.6, classified_as: 0.4, tested_by: 0.4, reached_via: 0.5 };
/** What the line says, read from its source to its target and from its target back to its source. */
export const RELATION_OUT: Record<RelationKind, string> = { exposes: "노출하는 호스트", weak_to: "취약한 취약점", classified_as: "분류", tested_by: "시험하는 시나리오", reached_via: "도달한 기법" };
export const RELATION_IN: Record<RelationKind, string> = { exposes: "이 호스트를 가진 환경", weak_to: "이 취약점이 있는 환경", classified_as: "이 분류의 취약점", tested_by: "이 시나리오가 시험하는 취약점", reached_via: "이 기법으로 도달한 취약점" };

export const nodeColor = (node: GraphNode): string => {
  if (node.props["asset_id"]) return ({ external: "var(--chart-red)", web: "var(--chart-blue)", api: "var(--chart-cyan)", service: "var(--chart-green)", database: "var(--chart-violet)", other: "var(--muted-foreground)" } as Record<string, string>)[String(node.props["asset_type"])] || "var(--muted-foreground)";
  return node.kind === "weakness" && node.band ? BAND_COLOR[node.band] : KIND_COLOR[node.kind];
};

/** Rank within a band, so the worst weakness is drawn biggest: the eye goes to it first. */
export const nodeSize = (node: GraphNode, degree: number): number => {
  const base: Record<NodeKind, number> = { environment: 20, host: 9, weakness: 11, owasp: 11, technique: 9, scenario: 8 };
  const bump = node.kind === "weakness" && node.band ? (BAND_ORDER.length - BAND_ORDER.indexOf(node.band)) * 1.6 : 0;
  return (node.props["asset_id"] ? 16 : base[node.kind]) + bump + Math.min(degree, 8) * 0.5;
};

// Lucide icon paths on a 24x24 grid, drawn in white on the node's colour.
const ICON: Record<NodeKind, string> = {
  environment: `<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>`,
  host: `<rect width="20" height="8" x="2" y="2" rx="2" ry="2"/><rect width="20" height="8" x="2" y="14" rx="2" ry="2"/><line x1="6" x2="6.01" y1="6" y2="6"/><line x1="6" x2="6.01" y1="18" y2="18"/>`,
  weakness: `<path d="m8 2 1.88 1.88"/><path d="M14.12 3.88 16 2"/><path d="M9 7.13v-1a3.003 3.003 0 1 1 6 0v1"/><path d="M12 20c-3.3 0-6-2.7-6-6v-3a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v3c0 3.3-2.7 6-6 6"/><path d="M12 20v-9"/><path d="M6.53 9C4.6 8.8 3 7.1 3 5"/><path d="M6 13H2"/><path d="M3 21c0-2.1 1.7-3.9 3.8-4"/><path d="M20.97 5c0 2.1-1.6 3.8-3.5 4"/><path d="M22 13h-4"/><path d="M17.2 17c2.1.1 3.8 1.9 3.8 4"/>`,
  owasp: `<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>`,
  technique: `<circle cx="12" cy="12" r="10"/><line x1="22" x2="18" y1="12" y2="12"/><line x1="6" x2="2" y1="12" y2="12"/><line x1="12" x2="12" y1="6" y2="2"/><line x1="12" x2="12" y1="22" y2="18"/>`,
  scenario: `<circle cx="6" cy="19" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/><circle cx="18" cy="5" r="3"/>`,
};

export const iconPath = (kind: NodeKind) => ICON[kind];

/** The node as an image: a disc in its colour with the kind's icon, which is what sigma draws. */
export function nodeImage(kind: NodeKind, token: string): string {
  const color = resolveColor(token);
  // A light disc (ink in the dark theme) takes a dark icon, so the icon never disappears into it.
  const [r = 0, g = 0, b = 0] = (color.match(/\d+/g) ?? []).map(Number);
  const mark = 0.299 * r + 0.587 * g + 0.114 * b > 170 ? "#1c1e22" : "white";
  const scale = 52 / 24;
  const offset = (100 - 52) / 2;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100"><circle cx="50" cy="50" r="50" fill="${color}"/><g transform="translate(${offset},${offset}) scale(${scale})" fill="none" stroke="${mark}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${ICON[kind]}</g></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}
