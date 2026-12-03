import type { ScenarioTaxonomy } from "../scenario-library/useScenarioTaxonomy";
import { cweTitle, owaspTitle, techniqueTitle } from "../../constants/securityNames.ts";

/** What a scenario is about, as the standards name it: weaknesses (CWE), the OWASP Top 10 category they fall under and the ATT&CK techniques. */
export type Tags = { cwe: string[]; owasp: string[]; attack: string[] };
export const NO_TAGS: Tags = { cwe: [], owasp: [], attack: [] };

const unique = (items: Array<string | undefined | null>) => [...new Set(items.filter((item): item is string => Boolean(item)))];
/** `A03:2021` is shown as `A03`; the year is the same on every row of one list. */
const shortOwasp = (id: string) => id.split(":")[0];

export function tagsOf(taxonomy: ScenarioTaxonomy | undefined): Tags {
  if (!taxonomy) return NO_TAGS;
  return {
    cwe: unique(taxonomy.cwe?.map((entry) => entry.id)),
    owasp: unique(taxonomy.cwe?.map((entry) => entry.owasp?.id ? shortOwasp(entry.owasp.id) : undefined)),
    attack: unique(taxonomy.attack?.map((entry) => entry.id)),
  };
}

/** `CWE-79 +1 · A03 · T1190`: the first of each kind, and how many more there are. */
export function metaLine(tags: Tags): string {
  const first = (items: string[]) => (items.length ? `${items[0]}${items.length > 1 ? ` +${items.length - 1}` : ""}` : "");
  return [first(tags.cwe), first(tags.owasp), first(tags.attack)].filter(Boolean).join(" · ");
}

/** Everything the search should match on for one scenario: the ids and the names. */
export function tagText(taxonomy: ScenarioTaxonomy | undefined): string {
  if (!taxonomy) return "";
  return [
    ...(taxonomy.cwe ?? []).flatMap((entry) => [entry.id, entry.name, cweTitle(entry.id, entry.name), entry.owasp?.id, entry.owasp?.name, entry.owasp?.id ? owaspTitle(entry.owasp.id, entry.owasp.name) : null]),
    ...(taxonomy.attack ?? []).flatMap((entry) => [entry.id, entry.name, techniqueTitle(entry.id, entry.name), entry.tactic_id]),
  ].filter(Boolean).join(" ");
}

/** The union of several scenarios' tags, in the order they first appear. */
export function mergeTags(list: Tags[]): Tags {
  return { cwe: unique(list.flatMap((tags) => tags.cwe)), owasp: unique(list.flatMap((tags) => tags.owasp)), attack: unique(list.flatMap((tags) => tags.attack)) };
}

export type FacetOption = { id: string; label: string };

/** The OWASP categories and ATT&CK techniques present in a set of scenarios, for the two filters. */
export function facets(taxonomies: Array<ScenarioTaxonomy | undefined>): { owasp: FacetOption[]; attack: FacetOption[] } {
  const owasp = new Map<string, string>();
  const attack = new Map<string, string>();
  for (const taxonomy of taxonomies) {
    for (const entry of taxonomy?.cwe ?? []) if (entry.owasp?.id) {
      const code = shortOwasp(entry.owasp.id);
      owasp.set(code, owaspTitle(entry.owasp.id, entry.owasp.name) ?? entry.owasp.name ?? owasp.get(code) ?? "");
    }
    for (const entry of taxonomy?.attack ?? []) attack.set(entry.id, techniqueTitle(entry.id, entry.name) ?? entry.name ?? attack.get(entry.id) ?? "");
  }
  const toOptions = (map: Map<string, string>) => [...map.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([id, name]) => ({ id, label: name ? `${id} ${name}` : id }));
  return { owasp: toOptions(owasp), attack: toOptions(attack) };
}
