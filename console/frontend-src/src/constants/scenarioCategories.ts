import { msg } from "@/i18n";

/** User-facing scenario categories. Mirrors SCENARIO_CATEGORIES in console/backend/routers/scenarios.py. */
export const SCENARIO_CATEGORIES = [
  { id: "web", label: msg("Web (웹 애플리케이션)") },
  { id: "system", label: msg("System (OS·서버)") },
  { id: "network", label: msg("Network (네트워크)") },
  { id: "mobile", label: msg("Mobile (모바일 앱)") },
  { id: "cloud", label: msg("Cloud (클라우드)") },
  { id: "other", label: msg("Other (기타)") },
] as const;

export const UNKNOWN_ENVIRONMENT = "unknown";
