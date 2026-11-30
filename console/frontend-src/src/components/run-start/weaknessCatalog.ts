import { TECHNIQUE_WEAKNESS, attackOf } from "../scenario-builder/webTaxonomy.ts";
import { getLang } from "../../i18n/index.ts";
import { builderText } from "../scenario-builder/catalogCopy.ts";

/**
 * The weaknesses a Run can be aimed at from the start, without a scenario: each web attack technique the console knows, with the weakness (CWE),
 * the OWASP Top 10 category and the ATT&CK technique it maps to. The mapping is the one the scenario builder and the Run views already use.
 */
export type WeaknessEntry = { id: string; label: string; cwe: string; owasp: string; attack: string };
export const weaknessLabel = (entry: WeaknessEntry): string => getLang() === "ko" ? builderText(entry.label) : entry.label;

const ACRONYMS: Record<string, string> = { xss: "XSS", ssrf: "SSRF", csrf: "CSRF", xxe: "XXE", jwt: "JWT", sql: "SQL", nosql: "NoSQL", ldap: "LDAP", os: "OS", http: "HTTP", api: "API", url: "URL" };

/** `sql-injection` is shown as `SQL Injection`. */
export const labelOfTechnique = (id: string): string => id.split(/[-_]/).filter(Boolean).map((word) => ACRONYMS[word] ?? word[0].toUpperCase() + word.slice(1)).join(" ");

export const WEAKNESS_CATALOG: WeaknessEntry[] = Object.entries(TECHNIQUE_WEAKNESS)
  .map(([id, weakness]) => ({ id, label: labelOfTechnique(id), cwe: weakness.cwe, owasp: weakness.owasp.split(":")[0], attack: attackOf(id) }))
  .sort((a, b) => a.label.localeCompare(b.label));

export const MAX_WEAKNESSES = 5;

const byId = new Map(WEAKNESS_CATALOG.map((entry) => [entry.id, entry]));
export const weaknessById = (id: string): WeaknessEntry | undefined => byId.get(id);

/** Entries matching what was typed: the name, the CWE id, the OWASP category (`A03`) or the ATT&CK id. */
export function matchingWeaknesses(query: string): WeaknessEntry[] {
  const q = query.trim().toLowerCase();
  return q ? WEAKNESS_CATALOG.filter((entry) => `${weaknessLabel(entry)} ${entry.label} ${entry.id} ${entry.cwe} ${entry.owasp} ${entry.attack}`.toLowerCase().includes(q)) : WEAKNESS_CATALOG;
}

/** `SQL Injection (CWE-89, OWASP A03, ATT&CK T1190)`: the way the goal names a chosen weakness to the agent. */
export const describeWeakness = (entry: WeaknessEntry): string => `${entry.label} (${entry.cwe}, OWASP ${entry.owasp}, ATT&CK ${entry.attack})`;

/** What the agent is asked to look for: the chosen weaknesses first, then whatever the operator wrote. */
export function objectiveFor(ids: string[], goal: string): string {
  const named = ids.map((id) => byId.get(id)).filter((entry): entry is WeaknessEntry => Boolean(entry)).map(describeWeakness);
  const lead = named.length > 0 ? `Look for: ${named.join("; ")}.` : "";
  return [lead, goal.trim()].filter(Boolean).join("\n");
}
