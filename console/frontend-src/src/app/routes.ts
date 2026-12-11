import type { PressureBasis } from "../constants/pressure";

/** The five tabs of one Run in the post-run analysis. */
export const ANALYSIS_VIEWS = ["overview", "flow", "trace", "findings", "evidence", "replay", "report"] as const;

export type MemoryTab = "knowledge" | "graph";
export type AnalysisView = (typeof ANALYSIS_VIEWS)[number];

export type Route =
  | { page: "home"; experiment?: boolean }
  | { page: "environments"; name?: string; view?: "list" | "graph" }
  | { page: "roe"; environmentId?: string }
  | { page: "roe_results" }
  | { page: "alerts"; rule?: string; severity?: string }
  | { page: "case"; caseId: string }
  | { page: "analysis"; view?: AnalysisView; runId?: string; experiment?: boolean }
  | { page: "start" }
  | { page: "scenarios"; create?: boolean }
  | { page: "scenario"; scenarioId: string }
  | { page: "scenario_builder"; environmentId?: string; draftId?: string; scenarioId?: string; clone?: boolean }
  | { page: "detail"; scenarioId?: string; runId?: string; pressureBasis?: PressureBasis; view?: "scenario" | "pressure" | "outcome" }
  | { page: "monitor"; runId: string }
  | { page: "attack"; /** Open the matrix on this Run's layer with this technique selected. */ technique?: string; runId?: string }
  | { page: "threat" }
  | { page: "tools" }
  | { page: "llm" }
  | { page: "memory"; tab?: MemoryTab }
  | { page: "findings" }
  | { page: "policy_decisions" }

export const parseRoute = (pathname: string): Route => {
  const queryView = new URLSearchParams(window.location.search).get("view");
  const createScenario = new URLSearchParams(window.location.search).get("create") === "scenario";
  const view = queryView === "pressure" ? "pressure" : queryView === "outcome" ? "outcome" : "scenario";
  const analysis = /^\/analysis(?:\/([^/]+)(?:\/(overview|flow|trace|findings|evidence|replay|report))?)?\/?$/.exec(pathname);
  if (analysis) return { page: "analysis", ...(analysis[1] ? { runId: decodeURIComponent(analysis[1]), view: (analysis[2] as AnalysisView | undefined) ?? "overview" } : queryView === "experiment" ? { experiment: true } : {}) };
  const report = /^\/report(?:\/([^/]+))?\/?$/.exec(pathname);
  // The old address of the report: it is a page of Run analysis now.
  if (report) return report[1] ? { page: "analysis", runId: decodeURIComponent(report[1]), view: "report" } : { page: "analysis" };
  if (pathname === "/live" || pathname === "/live/") return { page: "start" };
  const monitor = /^\/runs\/([^/]+)\/live\/?$/.exec(pathname);
  if (monitor) return { page: "monitor", runId: decodeURIComponent(monitor[1]) };
  const canonicalRun = /^\/runs\/([^/]+)(?:\/(?:trace|report))?\/?$/.exec(pathname);
  if (canonicalRun) {
    return pathname.endsWith("/report")
      ? { page: "analysis", runId: decodeURIComponent(canonicalRun[1]), view: "report" }
      : { page: "detail", runId: decodeURIComponent(canonicalRun[1]), view: "scenario" };
  }
  const browser = /^\/browser(?:\/([^/]+))?\/?$/.exec(pathname);
  // The old address of the browser replay: it is a page of Run analysis now.
  if (browser) return browser[1] ? { page: "analysis", runId: decodeURIComponent(browser[1]), view: "replay" } : { page: "analysis" };
  const run = /^\/run\/item\/([^/]+)\/?$/.exec(pathname);
  if (run) return { page: "detail", runId: decodeURIComponent(run[1]), view };
  if (/^\/run\/pressure\/[^/]+\/?$/.test(pathname)) return { page: "scenarios" };
  const m = /^\/run\/([^/]+)\/?$/.exec(pathname);
  if (m) return { page: "detail", scenarioId: decodeURIComponent(m[1]), view };
  if (pathname === "/run" || pathname === "/run/") return { page: "scenarios" };
  if (pathname === "/alerts" || pathname === "/alerts/") {
    const params = new URLSearchParams(window.location.search);
    const rule = params.get("rule") ?? undefined;
    const severity = params.get("severity") ?? undefined;
    return { page: "alerts", ...(rule ? { rule } : {}), ...(severity ? { severity } : {}) };
  }
  const caseItem = /^\/cases\/([^/]+)\/?$/.exec(pathname);
  if (caseItem) return { page: "case", caseId: decodeURIComponent(caseItem[1]) };
  const attack = /^\/attack(?:\/(?:matrix|flow))?\/?$/.exec(pathname);
  if (attack) {
    const params = new URLSearchParams(window.location.search);
    const technique = params.get("technique") ?? undefined;
    const runId = params.get("run") ?? undefined;
    return { page: "attack", ...(technique ? { technique } : {}), ...(technique && runId ? { runId } : {}) };
  }
  if (pathname === "/threat" || pathname === "/threat/") return { page: "threat" };
  if (pathname === "/tools" || pathname === "/tools/") return { page: "tools" };
  if (pathname === "/system/llm" || pathname === "/system/llm/") return { page: "llm" };
  if (pathname === "/memory" || pathname === "/memory/") {
    const tab = new URLSearchParams(window.location.search).get("tab");
    return { page: "memory", ...(tab === "knowledge" || tab === "graph" ? { tab } : {}) };
  }
  if (pathname === "/environments" || pathname === "/environments/") {
    const envView = new URLSearchParams(window.location.search).get("view");
    return { page: "environments", ...(envView === "graph" ? { view: "graph" as const } : {}) };
  }
  const environment = /^\/environments\/([^/]+)\/?$/.exec(pathname);
  if (environment) return { page: "environments", name: decodeURIComponent(environment[1]) };
  if (pathname === "/roe/results" || pathname === "/roe/results/") return { page: "roe_results" };
  if (pathname === "/roe" || pathname === "/roe/") return { page: "roe", environmentId: new URLSearchParams(window.location.search).get("environment") || undefined };
  if (pathname === "/scenario-builder" || pathname === "/scenario-builder/") {
    const params = new URLSearchParams(window.location.search);
    return { page: "scenario_builder", environmentId: params.get("environment") || undefined, draftId: params.get("draft") || undefined, scenarioId: params.get("scenario") || undefined, clone: params.get("clone") === "1" || undefined };
  }
  if (pathname === "/start" || pathname === "/start/") return { page: "start" };
  const scenarioPage = /^\/scenarios\/([^/]+)\/?$/.exec(pathname);
  if (scenarioPage) return { page: "scenario", scenarioId: decodeURIComponent(scenarioPage[1]) };
  if (pathname === "/benchmark-workers" || pathname === "/benchmark-workers/") return { page: "start" };
  if (pathname === "/scenarios" || pathname === "/scenarios/" || createScenario) return { page: "scenarios", create: createScenario };
  if (pathname === "/runs" || pathname === "/runs/") return { page: "analysis" };
  if (pathname === "/findings" || pathname === "/findings/") return { page: "findings" };
  if (pathname === "/policy-decisions" || pathname === "/policy-decisions/") return { page: "policy_decisions" };
  return { page: "home", ...(pathname === "/" && queryView === "experiment" ? { experiment: true } : {}) };
};

/** The URL a route is shown at. Inverse of parseRoute for the canonical paths. */
export const routePath = (next: Route): string =>
  next.page === "analysis"
    ? next.runId ? `/analysis/${encodeURIComponent(next.runId)}${next.view && next.view !== "overview" ? `/${next.view}` : ""}` : next.experiment ? "/analysis?view=experiment" : "/analysis"
    : next.page === "monitor"
    ? `/runs/${encodeURIComponent(next.runId)}/live`
    : next.page === "detail"
    ? next.pressureBasis
      ? `/run/pressure/${encodeURIComponent(next.pressureBasis)}`
      : next.scenarioId
      ? `/run/${encodeURIComponent(next.scenarioId)}${next.view === "outcome" ? "?view=outcome" : ""}`
      : next.runId
        ? `/runs/${encodeURIComponent(next.runId)}/trace`
        : `/run${next.view === "pressure" ? "?view=pressure" : next.view === "outcome" ? "?view=outcome" : ""}`
    : next.page === "environments"
    ? next.name ? `/environments/${encodeURIComponent(next.name)}` : next.view === "graph" ? "/environments?view=graph" : "/environments"
    : next.page === "roe_results"
    ? "/roe/results"
    : next.page === "roe"
    ? `/roe${next.environmentId ? `?environment=${encodeURIComponent(next.environmentId)}` : ""}`
    : next.page === "scenario_builder"
    ? `/scenario-builder${next.environmentId || next.draftId || next.scenarioId ? `?${new URLSearchParams(Object.entries({ environment: next.environmentId, draft: next.draftId, scenario: next.scenarioId, clone: next.clone ? "1" : undefined }).filter((entry): entry is [string, string] => Boolean(entry[1])))}` : ""}`
    : next.page === "start"
    ? "/start"
    : next.page === "scenario"
    ? `/scenarios/${encodeURIComponent(next.scenarioId)}`
    : next.page === "scenarios"
    ? next.create ? "/scenarios?create=scenario" : "/scenarios"
    : next.page === "alerts"
    ? `/alerts${next.rule || next.severity ? `?${[next.rule && `rule=${encodeURIComponent(next.rule)}`, next.severity && `severity=${encodeURIComponent(next.severity)}`].filter(Boolean).join("&")}` : ""}`
    : next.page === "case"
    ? `/cases/${encodeURIComponent(next.caseId)}`
    : next.page === "attack"
    ? `/attack${next.technique ? `?technique=${encodeURIComponent(next.technique)}${next.runId ? `&run=${encodeURIComponent(next.runId)}` : ""}` : ""}`
    : next.page === "threat"
    ? "/threat"
    : next.page === "tools"
    ? "/tools"
    : next.page === "llm"
    ? "/system/llm"
    : next.page === "memory"
    ? `/memory${next.tab && next.tab !== "knowledge" ? `?tab=${next.tab}` : ""}`
    : next.page === "findings"
    ? "/findings"
    : next.page === "policy_decisions"
    ? "/policy-decisions"
    : next.page === "home" && next.experiment ? "/?view=experiment" : "/";
