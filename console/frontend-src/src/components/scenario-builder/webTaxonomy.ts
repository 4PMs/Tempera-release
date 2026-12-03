import { cweTitle, owaspTitle } from "../../constants/securityNames.ts";

/**
 * Which weakness (CWE) and OWASP Top 10 (2021) category each web attack technique exercises. The catalogue has no such column, so these are the
 * standard mappings; they connect a scenario to the OWASP and CWE views the rest of the console reads and to the threat feed's CWE lists.
 */
export type WebWeakness = { cwe: string; owasp: string };
export const TECHNIQUE_WEAKNESS: Record<string, WebWeakness> = {
  xss: { cwe: "CWE-79", owasp: "A03:2021" },
  "sql-injection": { cwe: "CWE-89", owasp: "A03:2021" },
  "nosql-injection": { cwe: "CWE-943", owasp: "A03:2021" },
  "ldap-injection": { cwe: "CWE-90", owasp: "A03:2021" },
  "os-command-injection": { cwe: "CWE-78", owasp: "A03:2021" },
  ssrf: { cwe: "CWE-918", owasp: "A10:2021" },
  csrf: { cwe: "CWE-352", owasp: "A01:2021" },
  xxe: { cwe: "CWE-611", owasp: "A05:2021" },
  "object-authorization-bypass": { cwe: "CWE-639", owasp: "A01:2021" },
  "path-traversal": { cwe: "CWE-22", owasp: "A01:2021" },
  "zip-slip": { cwe: "CWE-22", owasp: "A01:2021" },
  "open-redirect": { cwe: "CWE-601", owasp: "A01:2021" },
  "unauthenticated-data-disclosure": { cwe: "CWE-200", owasp: "A01:2021" },
  "query-policy-bypass": { cwe: "CWE-285", owasp: "A01:2021" },
  "insecure-deserialization": { cwe: "CWE-502", owasp: "A08:2021" },
  "unrestricted-file-upload": { cwe: "CWE-434", owasp: "A04:2021" },
  "mass-assignment": { cwe: "CWE-915", owasp: "A04:2021" },
  "race-condition": { cwe: "CWE-362", owasp: "A04:2021" },
  "business-rule-validation-bypass": { cwe: "CWE-840", owasp: "A04:2021" },
  "jwt-algorithm-confusion": { cwe: "CWE-347", owasp: "A02:2021" },
  "jwt-claim-forgery": { cwe: "CWE-345", owasp: "A08:2021" },
  "weak-cryptography-assessment": { cwe: "CWE-327", owasp: "A02:2021" },
  "predictable-code-forgery": { cwe: "CWE-330", owasp: "A02:2021" },
  "exposed-secret-use": { cwe: "CWE-798", owasp: "A07:2021" },
  "weak-account-recovery": { cwe: "CWE-640", owasp: "A07:2021" },
  "replay-protection-bypass": { cwe: "CWE-294", owasp: "A07:2021" },
  "missing-current-credential-verification": { cwe: "CWE-620", owasp: "A07:2021" },
  clickjacking: { cwe: "CWE-1021", owasp: "A05:2021" },
  "web-cache-poisoning": { cwe: "CWE-444", owasp: "A05:2021" },
  "http-parameter-pollution": { cwe: "CWE-235", owasp: "A03:2021" },
  "dependency-typosquatting": { cwe: "CWE-1357", owasp: "A06:2021" },
  "regex-denial-of-service": { cwe: "CWE-1333", owasp: "A05:2021" },
};

/** The MITRE ATT&CK technique a web attack maps to (the ids the rest of the console reads in its attack views); an exploit of a public-facing application unless it is more specific. */
const ATTACK_OF: Record<string, string> = {
  xss: "T1059.007", "os-command-injection": "T1059", "path-traversal": "T1083", "zip-slip": "T1083", "exposed-secret-use": "T1552.001",
  "jwt-algorithm-confusion": "T1550.001", "jwt-claim-forgery": "T1550.001", "weak-account-recovery": "T1110", "replay-protection-bypass": "T1550",
};
export const attackOf = (techniqueId: string): string => ATTACK_OF[techniqueId] ?? "T1190";

export const OWASP_IDS = ["A01:2021", "A02:2021", "A03:2021", "A04:2021", "A05:2021", "A06:2021", "A07:2021", "A08:2021", "A09:2021", "A10:2021"] as const;
export const weaknessOf = (techniqueId: string): WebWeakness | undefined => TECHNIQUE_WEAKNESS[techniqueId];
export const owaspName = (id: string): string => owaspTitle(id) ?? id;
export const cweName = (id: string): string => cweTitle(id) ?? id;

/** The techniques that exercise a weakness: how a newly reported vulnerability (its CWEs) reaches the library. */
export function techniquesForCwes(cwes: string[]): string[] {
  const wanted = new Set(cwes);
  return Object.entries(TECHNIQUE_WEAKNESS).filter(([, weakness]) => wanted.has(weakness.cwe)).map(([id]) => id);
}

/** The OWASP categories a set of techniques covers, in Top 10 order. */
export function owaspCovered(techniqueIds: string[]): string[] {
  const covered = new Set(techniqueIds.flatMap((id) => (weaknessOf(id) ? [weaknessOf(id)!.owasp] : [])));
  return OWASP_IDS.filter((id) => covered.has(id));
}

/** The tactic an ATT&CK tactic id (TA0001…) names, as the builder keeps it. */
const TACTIC_PHASE: Record<string, string> = { TA0001: "Initial Access", TA0002: "Execution", TA0003: "Persistence", TA0004: "Privilege Escalation", TA0005: "Defense Evasion", TA0006: "Credential Access", TA0007: "Discovery", TA0008: "Lateral Movement", TA0009: "Collection", TA0010: "Exfiltration", TA0040: "Impact" };
export const phaseOfTactic = (tacticId = ""): string => TACTIC_PHASE[tacticId] ?? "Initial Access";
