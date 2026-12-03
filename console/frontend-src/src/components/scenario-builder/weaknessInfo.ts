import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { bandOf, cvssScore, type Band } from "./cvss";
import { weaknessOf } from "./webTaxonomy";

/** The CVSS vector the catalogue holds for each weakness it knows, read once from its taxonomy. */
let cache: Map<string, string> | null = null;
let pending: Promise<Map<string, string>> | null = null;

function load(): Promise<Map<string, string>> {
  pending ??= (api.getTaxonomy() as Promise<{ scenarios?: Record<string, { cwe?: Array<{ id: string; cvss?: string }> }> }>)
    .then((taxonomy) => {
      const vectors = new Map<string, string>();
      for (const scenario of Object.values(taxonomy.scenarios ?? {})) for (const item of scenario.cwe ?? []) if (item.cvss && !vectors.has(item.id)) vectors.set(item.id, item.cvss);
      cache = vectors;
      return vectors;
    })
    .catch(() => { cache = new Map(); return cache; });
  return pending;
}

export function useCweVectors(): Map<string, string> {
  const [vectors, setVectors] = useState<Map<string, string>>(cache ?? new Map());
  useEffect(() => {
    let live = true;
    void load().then((next) => { if (live) setVectors(next); });
    return () => { live = false; };
  }, []);
  return vectors;
}

export type Risk = { cwe: string; owasp: string; score: number | null; band: Band | null };

/** What a technique's weakness is and how severe it is by CVSS, where the catalogue has a vector for it. */
export function techniqueRisk(techniqueId: string | undefined, vectors: Map<string, string>): Risk | undefined {
  const weakness = techniqueId ? weaknessOf(techniqueId) : undefined;
  if (!weakness) return undefined;
  const score = cvssScore(vectors.get(weakness.cwe));
  return { cwe: weakness.cwe, owasp: weakness.owasp, score, band: score === null ? null : bandOf(score) };
}
