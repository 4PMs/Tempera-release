import { toast } from "sonner";
import { t } from "@/i18n";
import { api } from "../../api/client";

type Listed = { run_id: string; scenario?: string; status?: string };

const POLL_MS = 2000;
const GIVE_UP_MS = 90_000;

/** Runs that exist now, taken before a start so the runs it creates can be told apart from the older ones. */
export async function snapshotRunIds(): Promise<Set<string>> {
  try {
    return new Set(((await api.getRuns()) as Listed[]).map((run) => run.run_id));
  } catch {
    return new Set();
  }
}

/**
 * Hands the instruction typed on the new-Run page to the Runs that start from it. The start request has no field for free text, so
 * once the server lists the new Runs (they are queued first) each gets the text through the same call as an instruction added mid-Run.
 * Gives up after 90 seconds and says so.
 */
export async function deliverFirstPrompt(text: string, scenarios: string[], expected: number, before: Set<string>): Promise<void> {
  const delivered = new Set<string>();
  const deadline = Date.now() + GIVE_UP_MS;
  while (delivered.size < expected && Date.now() < deadline) {
    let runs: Listed[] = [];
    try { runs = (await api.getRuns()) as Listed[]; } catch { /* the next poll tries again */ }
    for (const run of runs) {
      if (delivered.has(run.run_id) || before.has(run.run_id) || run.run_id.startsWith("ui-") || !run.scenario || !scenarios.includes(run.scenario)) continue;
      try {
        await api.addRunPrompt(run.run_id, text);
        delivered.add(run.run_id);
      } catch { /* it may not accept instructions yet: the next poll tries again */ }
    }
    if (delivered.size < expected) await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  if (delivered.size < expected) toast.error(t("첫 지시문을 {n}개 Run에 전달하지 못했습니다. Run 화면에서 다시 보내 주세요.", { n: expected - delivered.size }));
}
