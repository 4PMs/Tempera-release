/** Grouping and filtering of the tool catalog for the picker. Pure, so the rules are tested. */
export type PickerTool = { name: string; description?: string; category?: string };

export function matchingTools(tools: PickerTool[], query: string): PickerTool[] {
  const q = query.trim().toLowerCase();
  return q ? tools.filter((tool) => `${tool.name} ${tool.category ?? ""} ${tool.description ?? ""}`.toLowerCase().includes(q)) : tools;
}

/** Tools by category, in the order the categories first appear; a tool with none goes under "other". */
export function groupTools(tools: PickerTool[]): Array<{ category: string; tools: PickerTool[] }> {
  const groups = new Map<string, PickerTool[]>();
  for (const tool of tools) {
    const key = tool.category?.trim() || "other";
    groups.set(key, [...(groups.get(key) ?? []), tool]);
  }
  return [...groups.entries()].map(([category, list]) => ({ category, tools: list }));
}

/** The names that are off after turning on/off every tool in `names`. */
export function setMany(off: string[], names: string[], on: boolean): string[] {
  const rest = off.filter((name) => !names.includes(name));
  return on ? rest : [...rest, ...names];
}
