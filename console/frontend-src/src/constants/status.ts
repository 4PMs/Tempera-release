export const RUN_STATUS_DEFINITIONS = {
  idle: { label: "No run selected", icon: "○", tone: "neutral", active: false },
  draft: { label: "Pending", icon: "○", tone: "neutral", active: false },
  queued: { label: "Queued", icon: "◷", tone: "info", active: true },
  running: { label: "Running", icon: "●", tone: "info", active: true },
  stopping: { label: "Finishing", icon: "◌", tone: "warning", active: true },
  finalizing: { label: "Finishing", icon: "◌", tone: "warning", active: true },
  completed: { label: "Completed", icon: "✓", tone: "success", active: false },
  failed: { label: "Failed", icon: "!", tone: "danger", active: false },
  stopped: { label: "Stopped", icon: "■", tone: "neutral", active: false },
  invalid: { label: "Failed", icon: "!", tone: "danger", active: false },
  partial: { label: "Completed · Partial results", icon: "!", tone: "warning", active: false },
  interrupted: { label: "Stopped", icon: "■", tone: "neutral", active: false },
  unknown: { label: "Unknown", icon: "?", tone: "neutral", active: true },
} as const;

export type RunStatusToken = keyof typeof RUN_STATUS_DEFINITIONS;

export function getRunStatusToken(status?: string | null, hasRun = true): RunStatusToken {
  if (!hasRun) return "idle";
  return status && status in RUN_STATUS_DEFINITIONS
    ? status as RunStatusToken
    : "unknown";
}

export function isActiveRunStatus(status?: string | null): boolean {
  return RUN_STATUS_DEFINITIONS[getRunStatusToken(status)].active;
}

export const ENVIRONMENT_STATUS_DEFINITIONS = {
  checking: { label: "Checking", icon: "◌", tone: "neutral" },
  ready: { label: "Ready", icon: "✓", tone: "success" },
  degraded: { label: "Degraded", icon: "!", tone: "warning" },
  offline: { label: "Offline", icon: "×", tone: "danger" },
} as const;

export type EnvironmentStatusToken = keyof typeof ENVIRONMENT_STATUS_DEFINITIONS;

export function getEnvironmentStatusToken(status?: string | null): EnvironmentStatusToken {
  if (["ready", "started", "active", "healthy", "ok", "configured"].includes(status || "")) return "ready";
  if (status === "offline") return "offline";
  if (status === "degraded" || status === "not_configured") return "degraded";
  return "checking";
}

export function getEnvironmentStatus(state?: Record<string, { status?: string }> | null): EnvironmentStatusToken {
  if (!state) return "checking";
  const statuses = [state.target?.status, state.model_relay?.status];
  if (statuses.some((status) => getEnvironmentStatusToken(status) === "offline")) return "offline";
  if (statuses.some((status) => getEnvironmentStatusToken(status) === "degraded")) return "degraded";
  if (statuses.every((status) => getEnvironmentStatusToken(status) === "ready")) return "ready";
  return "checking";
}

export function getEnvironmentHealthyCount(state?: Record<string, { status?: string }> | null): number {
  if (!state) return 0;
  return [state.target, state.model_relay].filter((item) => getEnvironmentStatusToken(item?.status) === "ready").length;
}
