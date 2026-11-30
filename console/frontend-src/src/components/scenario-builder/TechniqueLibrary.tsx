import { useEffect, useMemo, useState } from "react";
import { t, useLang } from "@/i18n";
import { Plus, X } from "@/components/ui/icons";
import { Button } from "../ui/button";
import { api } from "../../api/client";
import { Input } from "../ui/input";
import { Segmented } from "../ui/segmented";
import { TECHNIQUE_ICON } from "./FlowCanvas";
import type { Technique } from "./TechniqueChooser";
import { MOVES } from "./flowModel";
import { phaseIndex, phaseLabel, roleLabel, techniqueMeta, type RoleId } from "./techniqueMeta";
import { TEMPLATES, type ScenarioTemplate } from "./templates";
import { attackOf, cweName, owaspName, techniquesForCwes, weaknessOf } from "./webTaxonomy";
import { builderText } from "./catalogCopy";
import { techniqueRisk, useCweVectors } from "./weaknessInfo";

type Kev = { cve_id: string; vendor: string; product: string; vuln_name: string; date_added: string; cwes: string[] };
type Finding = { id: string; name?: string | null; status?: string | null; score?: { band?: string | null } | null };
type Tab = "techniques" | "templates" | "evidence";
/** Where a step came from, kept with it: `threat:CVE-…` for a reported vulnerability, `finding:CWE-…` for something one of our own Runs found. */
export type Evidence = string;

/** The technique as an ATT&CK operator reads it: the technique id, then the weakness it exercises. */
const Meta = ({ id }: { id: string }) => {
  const vectors = useCweVectors();
  const weakness = weaknessOf(id);
  const risk = techniqueRisk(id, vectors);
  return <span className="block truncate font-mono text-xs text-muted-foreground" title={weakness ? `${cweName(weakness.cwe)} · ${owaspName(weakness.owasp)}` : undefined}>{attackOf(id)}{weakness ? ` · ${weakness.cwe} · ${weakness.owasp.slice(0, 3)}` : ""}{risk?.score != null ? ` · ${risk.score.toFixed(1)}` : ""}</span>;
};

/**
 * VECTR's Library: the web attack techniques a scenario is made of, read by their ATT&CK id. The second tab is what a scenario can be built from: what our
 * own Runs found in this environment, and what was newly reported (CISA KEV); each entry adds the techniques that exercise its weakness.
 */
export function TechniqueLibrary({ techniques, environment, after, onAdd, onTemplate, onClose }: { techniques: Technique[]; environment: string; after?: RoleId; onAdd: (technique: Technique, evidence?: Evidence) => void; onTemplate: (template: ScenarioTemplate) => void; onClose: () => void }) {
  const [tab, setTab] = useState<Tab>("techniques");
  const [query, setQuery] = useState("");
  const [threats, setThreats] = useState<Kev[] | null>(null);
  const [findings, setFindings] = useState<Finding[] | null>(null);
  const lang = useLang();
  useEffect(() => {
    if (tab !== "evidence") return undefined;
    let live = true;
    if (!threats) (api.getKevEntries({ limit: 200 }) as Promise<{ items: Kev[] }>).then((result) => { if (live) setThreats(result.items ?? []); }).catch(() => { if (live) setThreats([]); });
    if (!findings && environment) (api.getEnvironmentFindings(environment, { patch_id: "none" }) as Promise<{ findings?: Finding[] }>).then((result) => { if (live) setFindings(result.findings ?? []); }).catch(() => { if (live) setFindings([]); });
    return () => { live = false; };
  }, [tab, threats, findings, environment]);
  const byId = useMemo(() => new Map(techniques.map((item) => [item.id, item])), [techniques]);
  /** A template is offered only when the library has every technique in it, so pressing one always adds the whole chain. */
  const ready = useMemo(() => TEMPLATES.filter((template) => template.steps.every((item) => byId.has(item.technique))), [byId]);
  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return techniques
      .filter((item) => !needle || `${builderText(item.label)} ${item.label} ${item.id} ${attackOf(item.id)} ${weaknessOf(item.id)?.cwe ?? ""} ${weaknessOf(item.id)?.owasp ?? ""} ${item.description}`.toLowerCase().includes(needle))
      .sort((a, b) => phaseIndex(techniqueMeta(a.id, a.label).phase) - phaseIndex(techniqueMeta(b.id, b.label).phase) || a.id.localeCompare(b.id));
  }, [techniques, query, lang]);
  const matches = (cwes: string[]) => techniquesForCwes(cwes).filter((id) => byId.has(id));
  const fromFindings = useMemo(() => (findings ?? []).filter((item) => (item.status ?? "open") === "open").map((item) => ({ item, matches: matches([item.id]) })).filter((entry) => entry.matches.length > 0), [findings, byId]);
  const fromThreats = useMemo(() => (threats ?? []).map((entry) => ({ entry, matches: matches(entry.cwes) })).filter((item) => item.matches.length > 0).slice(0, 30), [threats, byId]);
  const adders = (ids: string[], evidence: Evidence, label: string) => (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {ids.map((id) => (
        <button key={id} type="button" onClick={() => onAdd(byId.get(id)!, evidence)} className="inline-flex h-6 items-center gap-1 rounded-md border border-border bg-transparent px-2 text-xs text-foreground shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring" aria-label={`${t("공격 단계로 추가")}: ${builderText(byId.get(id)!.label)} (${label})`}>
          <Plus className="size-3" aria-hidden />{builderText(byId.get(id)!.label)}
        </button>
      ))}
    </div>
  );
  return (
    <aside className="flex h-full min-h-0 flex-col bg-card" aria-label={t("기법 라이브러리")}>
      <header className="flex h-10 items-center justify-between border-b border-border px-4"><h2 className="m-0 text-sm font-medium">{t("기법 라이브러리")}</h2><div className="flex items-center gap-1"><span className="text-xs tabular-nums text-muted-foreground">{tab === "techniques" ? techniques.length : ready.length + fromFindings.length + fromThreats.length}</span><Button variant="ghost" size="icon" aria-label={t("닫기")} title="Esc" onClick={onClose}><X className="size-4" /></Button></div></header>
      <div className="space-y-2 border-b border-border p-3">
        <Segmented<Tab> size="sm" label={t("보기")} value={tab} onChange={setTab} options={[{ value: "techniques", label: t("공격 기법") }, { value: "evidence", label: t("출발점") }]} />
        {tab === "techniques" && <Input value={query} placeholder={t("공격 기법, ATT&CK, CWE, OWASP 검색")} aria-label={t("공격 기법 검색")} onChange={(event) => setQuery(event.target.value)} />}
      </div>
      {tab === "techniques" ? (
        <ul className="m-0 min-h-0 flex-1 list-none overflow-y-auto p-0">
          {shown.map((item, index) => {
            const meta = techniqueMeta(item.id, item.label);
            const Icon = TECHNIQUE_ICON[meta.icon];
            const blocked = after !== undefined && !MOVES[after].includes(meta.role);
            const heading = index === 0 || techniqueMeta(shown[index - 1]!.id, shown[index - 1]!.label).phase !== meta.phase;
            return (
              <li key={item.id} className="border-b border-border" title={blocked ? t("{from}에서 바로 갈 수 없음", { from: roleLabel(after!) }) : undefined}>
                {heading && <p className="m-0 bg-muted/50 px-4 py-1.5 text-xs text-muted-foreground">{phaseLabel(meta.phase)}</p>}
                <button type="button" onClick={() => onAdd(item)} className={`group flex w-full items-center gap-3 border-0 bg-transparent px-4 py-1.5 text-left text-foreground shadow-none outline-none hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring ${blocked ? "opacity-50" : ""}`} aria-label={`${t("공격 단계로 추가")}: ${builderText(item.label)}`}>
                  <span className="grid size-7 shrink-0 place-items-center rounded-md bg-muted"><Icon className="size-4" aria-hidden /></span>
                  <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{builderText(item.label)}</span><Meta id={item.id} /></span>
                  <Plus className="size-4 shrink-0 text-muted-foreground group-hover:text-foreground" aria-hidden />
                </button>
              </li>
            );
          })}
          {shown.length === 0 && <li className="px-4 py-8 text-center text-sm text-muted-foreground">{t("일치하는 공격 기법이 없습니다")}</li>}
        </ul>
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto" aria-label={t("출발점")}>
          {ready.length > 0 && <>
            <p className="m-0 bg-muted/50 px-4 py-1.5 text-xs text-muted-foreground">{t("템플릿")}</p>
        <ul className="m-0 list-none p-0" aria-label={t("템플릿")}>
          {ready.map((template) => {
            return (
              <li key={template.id} className="border-b border-border">
                <button type="button" onClick={() => onTemplate(template)} className="group flex w-full flex-col gap-1 border-0 bg-transparent px-4 py-3 text-left text-foreground shadow-none outline-none hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring" aria-label={`${t("공격 단계로 추가")}: ${template.title}`}>
                  <span className="flex items-center justify-between gap-2"><span className="text-sm font-medium">{template.title}</span><Plus className="size-4 shrink-0 text-muted-foreground group-hover:text-foreground" aria-hidden /></span>
                  <span className="text-xs leading-snug text-muted-foreground">{template.objective}</span>
                  <span className="truncate font-mono text-xs text-muted-foreground">{template.steps.map((item) => attackOf(item.technique)).join(" → ")}</span>
                </button>
              </li>
            );
          })}
        </ul>
          </>}
          <p className="m-0 bg-muted/50 px-4 py-1.5 text-xs text-muted-foreground">{t("이 환경의 취약점 항목")}</p>
          <ul className="m-0 list-none p-0">
            {findings === null && <li className="px-4 py-4 text-sm text-muted-foreground">{t("불러오는 중")}</li>}
            {fromFindings.map(({ item, matches: ids }) => (
              <li key={item.id} className="border-b border-border px-4 py-3">
                <p className="m-0 flex items-baseline justify-between gap-2"><span className="font-mono text-xs">{item.id}</span>{item.score?.band && <span className="text-xs text-muted-foreground">{item.score.band}</span>}</p>
                <p className="m-0 mt-0.5 text-sm">{cweName(item.id)}</p>
                {adders(ids, `finding:${item.id}`, item.id)}
              </li>
            ))}
            {findings && fromFindings.length === 0 && <li className="px-4 py-4 text-sm text-muted-foreground">{t("재현할 미해결 취약점 항목이 없습니다")}</li>}
          </ul>
          <p className="m-0 bg-muted/50 px-4 py-1.5 text-xs text-muted-foreground">{t("신규 위협")}</p>
          <ul className="m-0 list-none p-0">
            {threats === null && <li className="px-4 py-4 text-sm text-muted-foreground">{t("불러오는 중")}</li>}
            {fromThreats.map(({ entry, matches: ids }) => (
              <li key={entry.cve_id} className="border-b border-border px-4 py-3">
                <p className="m-0 flex items-baseline justify-between gap-2"><span className="font-mono text-xs">{entry.cve_id}</span><span className="shrink-0 text-xs tabular-nums text-muted-foreground">{entry.date_added}</span></p>
                <p className="m-0 mt-0.5 text-sm" title={entry.vuln_name}>{cweName(entry.cwes.find((cwe) => ids.some((id) => weaknessOf(id)?.cwe === cwe)) ?? "") || builderText(entry.vuln_name)}</p>
                <p className="m-0 text-xs text-muted-foreground">{entry.vendor} · {entry.product}</p>
                {adders(ids, `threat:${entry.cve_id}`, entry.cve_id)}
              </li>
            ))}
            {threats && fromThreats.length === 0 && <li className="px-4 py-4 text-sm text-muted-foreground">{t("연결된 신규 위협이 없습니다")}</li>}
          </ul>
        </div>
      )}
    </aside>
  );
}
