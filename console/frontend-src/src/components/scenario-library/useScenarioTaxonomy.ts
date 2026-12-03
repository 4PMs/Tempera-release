import { useEffect, useState } from "react";
import { api } from "../../api/client";

export type ScenarioTaxonomy = { cwe: Array<{ id: string; name?: string; cvss?: string | null; owasp?: { id: string; name?: string } | null }>; attack: Array<{ id: string; name?: string; tactic_id?: string }> };

let cache: Record<string, ScenarioTaxonomy> | null = null;
let pending: Promise<Record<string, ScenarioTaxonomy>> | null = null;

/** What the catalogue records about each scenario's weakness and ATT&CK mapping, read once; a scenario it does not describe has no entry. */
export function useScenarioTaxonomy(): Record<string, ScenarioTaxonomy> {
  const [taxonomy, setTaxonomy] = useState<Record<string, ScenarioTaxonomy>>(cache ?? {});
  useEffect(() => {
    let live = true;
    pending ??= (api.getTaxonomy() as Promise<{ scenarios?: Record<string, ScenarioTaxonomy> }>).then((result) => (cache = result.scenarios ?? {})).catch(() => (cache = {}));
    void pending.then((next) => { if (live) setTaxonomy(next); });
    return () => { live = false; };
  }, []);
  return taxonomy;
}
