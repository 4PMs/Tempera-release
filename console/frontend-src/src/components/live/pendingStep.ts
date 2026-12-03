/** The step a Run page should show when it opens: set by whoever sends the reader there (an alert), taken once by the page. */
let pending: { runId: string; seq: number } | null = null;

export const setPendingStep = (runId: string, seq: number): void => { pending = { runId, seq }; };

/** The waiting step of this Run, once: asking again gets nothing. */
export function takePendingStep(runId: string): number | null {
  if (!pending || pending.runId !== runId) return null;
  const { seq } = pending;
  pending = null;
  return seq;
}

/** Take the reader to the step's card in the feed and mark it for a moment. False while the card is not on the page yet. */
export function showStepCard(seq: number): boolean {
  const card = document.getElementById(`run-step-${seq}`);
  if (!card) return false;
  card.scrollIntoView({ block: "center" });
  card.classList.add("rounded-lg", "ring-2", "ring-primary/40", "ring-offset-4", "ring-offset-background");
  window.setTimeout(() => card.classList.remove("ring-2", "ring-primary/40", "ring-offset-4", "ring-offset-background"), 2200);
  return true;
}
