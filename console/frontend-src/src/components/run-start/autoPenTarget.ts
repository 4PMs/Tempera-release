export type AutoPenTask = { task: string; category?: string; index?: number; target_ip?: string };

/** A selectable IP must identify exactly one task in the worker's pinned fixture. */
export function taskForTargetIp(tasks: AutoPenTask[], targetIp: string): AutoPenTask | null {
  const matches = tasks.filter((task) => task.target_ip === targetIp.trim());
  return matches.length === 1 ? matches[0] : null;
}

export function autoPenRequest(task: AutoPenTask, model: string, maxSteps: number, provider: "deepseek" | "ollama" = "deepseek") {
  if (!task.target_ip) throw new Error("대상 IP가 없는 문제입니다.");
  if (!model.trim() || !Number.isInteger(maxSteps) || maxSteps < 1 || maxSteps > 100) throw new Error("실행 설정이 올바르지 않습니다.");
  return { target_ip: task.target_ip, provider, model: model.trim(), max_steps: maxSteps };
}
