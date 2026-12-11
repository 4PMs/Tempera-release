import { useCallback, useEffect, useState } from "react";
import { msg } from "../i18n";
import { api } from "../api/client";
import type { Scenario } from "../components/scenario/types";
import { MOCK_DATA_ENABLED, MOCK_SCENARIOS } from "./mockData";

/** Scenario catalogue. Editing screens patch it in place through setScenarios. */
export function useScenarios() {
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const reload = useCallback(() => setRevision((value) => value + 1), []);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    if (MOCK_DATA_ENABLED) {
      setScenarios(MOCK_SCENARIOS);
      setLoading(false);
      return () => { active = false; };
    }
    api
      .getScenarios()
      .then((next) => { if (active) setScenarios(Array.isArray(next) ? next : []); })
      .catch(() => { if (active) setError(msg("시나리오를 불러오지 못했습니다. MySQL 연결을 확인해 주세요.")); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [revision]);
  return { scenarios, setScenarios, loading, error, reload };
}
