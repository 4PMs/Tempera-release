import { useEffect, useRef } from "react";
import { toast } from "@/components/ui/sonner";
import { t } from "@/i18n";
import { isActiveRunStatus } from "../constants/status";
import type { PageRun } from "../components/run-history/types";

const BASE_TITLE = typeof document === "undefined" ? "" : document.title;

/**
 * Tells you when a Run you were not looking at has ended (after the notifications of OpenHands when its agent changes state): a toast
 * with a button to the Run, and, while the tab is in the background, a mark on the tab title until you come back.
 * Only Runs seen going and then ended count, so opening the console does not announce old Runs.
 */
export function useRunNotifications(runs: PageRun[], titleOf: (run: PageRun) => string, onOpen: (run: PageRun) => void, watching?: string) {
  const seen = useRef(new Map<string, boolean>());
  const flashed = useRef(false);

  useEffect(() => {
    const clear = () => { if (flashed.current) { document.title = BASE_TITLE; flashed.current = false; } };
    window.addEventListener("focus", clear);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) clear(); });
    return () => window.removeEventListener("focus", clear);
  }, []);

  const ended = useRef<PageRun[]>([]);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  useEffect(() => {
    for (const run of runs) {
      const active = isActiveRunStatus(run.status);
      const wasActive = seen.current.get(run.run_id);
      seen.current.set(run.run_id, active);
      if (!wasActive || active || run.run_id === watching) continue;
      ended.current.push(run);
    }
    if (!ended.current.length) return;
    // A batch ends Run after Run: wait a moment and say it once.
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const batch = ended.current.splice(0);
      if (batch.length === 1) {
        const [run] = batch;
        const stopped = run.status === "stopped" || run.status === "interrupted";
        const message = `${titleOf(run)} · ${stopped ? t("중단됨") : run.status === "failed" || run.status === "invalid" ? t("실패") : t("끝났습니다")}`;
        toast(message, { id: "runs-ended", duration: 10_000, action: { label: t("열기"), onClick: () => onOpen(run) } });
      } else {
        const failed = batch.filter((run) => run.status === "failed" || run.status === "invalid").length;
        toast(t("Run {n}개가 끝났습니다", { n: batch.length }) + (failed ? ` · ${t("실패 {n}", { n: failed })}` : ""), { id: "runs-ended", duration: 10_000, action: { label: t("열기"), onClick: () => onOpen(batch[0]) } });
      }
      if (document.hidden) {
        document.title = `● ${BASE_TITLE}`;
        flashed.current = true;
      }
    }, 1500);
  }, [runs, titleOf, onOpen, watching]);
}
