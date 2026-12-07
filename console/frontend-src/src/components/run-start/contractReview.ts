import { api } from "@/api/client";
import { t } from "@/i18n";

/** The agent config the server would write for a start request (POST /api/runs/contract-preview). The dialog shows this answer, not a calculation of the page. */
export type Contract = Record<string, any>;
export type Review = { contract: Contract; count: number; entered: string; draft: boolean };
type Reviewer = (review: Review) => Promise<boolean>;

let reviewer: Reviewer | null = null;
/** The dialog mounted in the app registers itself here; the returned function removes it. */
export function setReviewer(next: Reviewer): () => void {
  reviewer = next;
  return () => { if (reviewer === next) reviewer = null; };
}

export const CANCELLED = "시작을 취소했습니다.";

/**
 * Before a Run is started, the request goes to the server's contract preview and the answer is shown for a decision. A request the
 * backend would refuse is refused here with its reason, and nothing starts. Resolves to a message when it must not start, else undefined.
 */
export async function reviewBeforeStart(request: object, count: number, draft: boolean): Promise<string | undefined> {
  let contract: Contract;
  try {
    contract = await api.previewRunContract(request) as Contract;
  } catch (error) {
    return error instanceof Error && error.message ? error.message : t("서버에 연결하지 못했습니다. Run을 시작하지 않았습니다.");
  }
  if (!reviewer) return undefined;
  const body = request as { target_url?: string; target?: string };
  return (await reviewer({ contract, count, entered: body.target_url || body.target || "", draft })) ? undefined : t(CANCELLED);
}
