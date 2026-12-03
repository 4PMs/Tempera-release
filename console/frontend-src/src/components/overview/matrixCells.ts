import { TACTICS, TECHNIQUES, type Tactic } from "../attack/attackData.ts";
import { reachedShare, type Technique } from "./findingsFeed.ts";

export type MatrixCell = { id: string; name: string; reached: number; evaluated: number; share: number };
export type MatrixColumn = { tactic: Tactic; cells: MatrixCell[]; total: number };

const TACTICS_OF = new Map(TECHNIQUES.map((technique) => [technique.id, technique.tactics]));

/** The tactics a technique sits under in ATT&CK. A sub-technique (T1059.007) takes its parent's; unknown ids fall back to what the server named. */
export function tacticsOf(technique: Pick<Technique, "id" | "tactic_id">): string[] {
  const known = TACTICS_OF.get(technique.id.split(".")[0]);
  return known ?? (technique.tactic_id ? [technique.tactic_id] : []);
}

/**
 * The ATT&CK matrix reduced to what was tried: every tactic is a column in ATT&CK order (so an empty one shows where nothing was
 * tested), and under it a cell per tested technique, the most reached first. `cells` is cut to `limit`; `total` is how many there were.
 */
export function miniMatrix(techniques: Technique[], limit = 3): MatrixColumn[] {
  return TACTICS.map((tactic) => {
    const cells = techniques
      .filter((technique) => technique.evaluated > 0 && tacticsOf(technique).includes(tactic.id))
      .map((technique) => ({ id: technique.id, name: technique.name ?? technique.id, reached: technique.reached, evaluated: technique.evaluated, share: reachedShare(technique) ?? 0 }))
      .sort((a, b) => b.share - a.share || b.evaluated - a.evaluated || a.id.localeCompare(b.id));
    return { tactic, cells: cells.slice(0, limit), total: cells.length };
  });
}
