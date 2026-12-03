import { useEffect, useState } from "react";
import { api } from "@/api/client";

export type RunLabel = { label: string | null; tags: string[] };

/** The names and tags Runs were started with, by Run id. Read again when `key` changes (a new Run may have appeared); a failed read leaves the last one. */
export function useRunLabels(key: unknown): Record<string, RunLabel> {
  const [labels, setLabels] = useState<Record<string, RunLabel>>({});
  useEffect(() => {
    let current = true;
    api.getRunLabels().then((body) => { if (current) setLabels(body.labels); }).catch(() => undefined);
    return () => { current = false; };
  }, [key]);
  return labels;
}
