import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { Control, ControlLinks, Framework } from "./coverage";

export type ControlCatalog = {
  frameworks: Framework[];
  controls: Control[];
  links: ControlLinks;
  byId: Map<string, Control>;
  /** True once the first load finished. */
  loaded: boolean;
  /** Why the catalog could not be loaded (backend down, not signed in, old backend); null when the request worked. */
  error: string | null;
  /** Fetch the catalog again. */
  reload: () => void;
  /** True when a checklist has been imported; the whole feature stays hidden until then. */
  available: boolean;
  saveLinks: (scenarioId: string, controlIds: string[]) => Promise<void>;
};

const asList = <T,>(value: unknown): T[] => (Array.isArray(value) ? (value as T[]) : []);
const VISIBLE_FRAMEWORKS = new Set(["wstg", "mastg"]);

/** Control catalog, framework list and scenario links (loaded once per mounted page). */
export function useControls(): ControlCatalog {
  const [frameworks, setFrameworks] = useState<Framework[]>([]);
  const [controls, setControls] = useState<Control[]>([]);
  const [links, setLinks] = useState<ControlLinks>({});
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const reload = useCallback(() => { setLoaded(false); setAttempt((value) => value + 1); }, []);

  useEffect(() => {
    let cancelled = false;
    // An older backend without the control routes must not break the page: a failure leaves the catalog empty, with the reason in `error`.
    Promise.all([api.getControlFrameworks(), api.getControls(), api.getControlLinks()])
      .then(([nextFrameworks, nextControls, nextLinks]) => {
        if (cancelled) return;
        setError(null);
        setFrameworks(asList<Framework>(nextFrameworks).filter((item) => VISIBLE_FRAMEWORKS.has(item.key)));
        setControls(asList<Control>(nextControls).filter((item) => VISIBLE_FRAMEWORKS.has(item.framework)));
        setLinks(nextLinks && typeof nextLinks === "object" && !Array.isArray(nextLinks) ? (nextLinks as ControlLinks) : {});
      })
      .catch((reason: unknown) => { if (!cancelled) setError(reason instanceof Error && reason.message ? reason.message : String(reason)); })
      .finally(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [attempt]);

  const saveLinks = useCallback(async (scenarioId: string, controlIds: string[]) => {
    const saved = asList<Control>(await api.putScenarioControls(scenarioId, controlIds)).map((control) => control.id);
    setLinks((current) => {
      const next = { ...current };
      if (saved.length) next[scenarioId] = saved;
      else delete next[scenarioId];
      return next;
    });
  }, []);

  const byId = useMemo(() => new Map(controls.map((control) => [control.id, control])), [controls]);
  return { frameworks, controls, links, byId, loaded, error, reload, available: frameworks.length > 0, saveLinks };
}
