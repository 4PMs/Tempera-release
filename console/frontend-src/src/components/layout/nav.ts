import { msg } from "@/i18n";
import { Bot, Brain, ClipboardList, Database, Share2, ShieldCheck, Wrench, Fingerprint, Grid3x3, LayoutDashboard, Network, Play, Route, Server, Siren, ShieldAlert, Terminal, type LucideIcon } from "@/components/ui/icons";

export type NavPage = "home" | "environments" | "roe" | "roe_results" | "scenario_builder" | "start" | "scenarios" | "analysis" | "attack" | "alerts" | "threat" | "tools" | "llm" | "memory" | "findings" | "policy_decisions";
export type NavItem = {
  id: string;
  label: string;
  hint: string;
  icon: LucideIcon;
  page: NavPage;
  /** Which view of the page the item opens, when a page has several. */
  view?: string;
};
/** A sidebar row: one page, or one view of a page. Flat, as the harness lists it. */
const leaf = (id: string, label: string, icon: LucideIcon, page: NavPage, view?: string): NavItem => ({ id, label: msg(label), hint: "", icon, page, view: view as NavItem["view"] });

/** A sidebar entry: a page on its own, or a toggle group whose rows are its pages. No captions. */
export type SidebarEntry = { kind: "item"; item: NavItem } | { kind: "group"; id: string; label: string; icon: LucideIcon; items: NavItem[] };
const group = (id: string, label: string, icon: LucideIcon, items: NavItem[]): SidebarEntry => ({ kind: "group", id, label: msg(label), icon, items });

/**
 * The sidebar, as the product owner listed it: 개요 and 도구 카탈로그 stand alone; the rest are toggle groups.
 * 알림 holds the cases (a case is a memo on an alert), so cases have no row of their own.
 */
export const SIDEBAR_ENTRIES: SidebarEntry[] = [
  { kind: "item", item: leaf("home", "개요", LayoutDashboard, "home") },
  group("env", "환경 선택", Server, [
    leaf("environments-list", "자산 목록", Server, "environments", "list"),
    leaf("environments-graph", "자산 그래프", Network, "environments", "graph"),
    leaf("roe", "RoE 설정", ShieldAlert, "roe"),
  ]),
  group("scenario", "시나리오", Route, [
    leaf("scenario-builder", "시나리오 조립", Wrench, "scenario_builder"),
    leaf("scenarios", "시나리오 목록", Route, "scenarios"),
  ]),
  { kind: "item", item: leaf("tools", "도구 카탈로그", Terminal, "tools") },
  { kind: "item", item: leaf("llm", "LLM 모델", Bot, "llm") },
  group("memory", "에이전트 지식", Brain, [
    leaf("memory-knowledge", "지식", Database, "memory", "knowledge"),
    leaf("memory-graph", "지식 그래프", Share2, "memory", "graph"),
  ]),
  group("run", "Run 실행", Play, [
    leaf("start", "팬테스팅", Play, "start"),
    leaf("alerts", "agent 실행경고", Siren, "alerts"),
  ]),
  group("analysis", "Run 분석", ClipboardList, [
    leaf("runs", "단일 Run 분석", ClipboardList, "analysis"),
    leaf("findings", "취약점 항목", Fingerprint, "findings"),
    leaf("roe-results", "RoE 결과", ShieldCheck, "roe_results"),
    leaf("policy-decisions", "정책 결정 기록", ShieldAlert, "policy_decisions"),
    leaf("attack", "ATT&CK", Grid3x3, "attack"),
    leaf("threat", "보안 위협 정보", ShieldAlert, "threat"),
  ]),
];

/** The command palette lists the same pages as the sidebar. */
export const NAV_ITEMS = SIDEBAR_ENTRIES.flatMap(entry => entry.kind === "group" ? entry.items : [entry.item]);
