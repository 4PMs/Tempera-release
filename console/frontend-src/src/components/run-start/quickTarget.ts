type Asker = () => Promise<string | null>;

let asker: Asker | null = null;
/** The dialog mounted in the app registers itself here; the returned function removes it. */
export function setTargetAsker(next: Asker): () => void {
  asker = next;
  return () => { if (asker === next) asker = null; };
}

/** The address the person types when no environment exists yet; null when they cancel or nothing can ask. */
export const askTarget = (): Promise<string | null> => (asker ? asker() : Promise.resolve(null));
