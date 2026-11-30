import { useState } from "react";
import { t, useLang } from "@/i18n";
import { builderText } from "./catalogCopy";
import { Braces, Check, Search, Shield, Tag, X } from "@/components/ui/icons";
import { Button } from "../ui/button";
import { Input } from "../ui/input";
import type { Asset } from "./ScenarioRouteGraph";

export type Technique = { id: string; label: string; description: string; variants: { id: string; label: string }[] };

const recommendationKeywords = (source?: Asset, target?: Asset) => {
  if (!source || !target) return [] as string[];
  const pair = `${source.asset_type}>${target.asset_type}`;
  const byPair: Record<string, string[]> = {
    "external>web": ["xss", "clickjacking", "csrf", "upload", "parameter", "secret"],
    "external>api": ["authorization", "bola", "mass", "parameter", "jwt", "secret"],
    "web>api": ["csrf", "authorization", "bola", "parameter", "jwt", "ssrf"],
    "api>service": ["business", "mass", "authorization", "jwt", "replay", "parameter"],
    "service>service": ["credential", "jwt", "replay", "secret", "command"],
    "api>database": ["sql", "nosql", "query", "credential"],
    "service>database": ["sql", "nosql", "query", "credential"],
  };
  return byPair[pair] || (target.asset_type === "database" ? ["sql", "nosql", "query", "credential"] : []);
};

export function TechniqueChooser({ techniques, selected, source, target, onChoose, onClose }: { techniques: Technique[]; selected: string; source?: Asset; target?: Asset; onChoose: (id: string) => void; onClose: () => void }) {
  const [mode, setMode] = useState<"browse" | "search">("browse");
  useLang();
  const [query, setQuery] = useState("");
  const keywords = recommendationKeywords(source, target);
  const isRecommended = (item: Technique) => keywords.some((keyword) => `${item.id} ${item.label}`.toLocaleLowerCase().includes(keyword));
  const matches = techniques.filter((item) => `${builderText(item.label)} ${item.label} ${item.id} ${item.description}`.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase())).sort((left, right) => Number(isRecommended(right)) - Number(isRecommended(left)));
  return <div className="absolute right-0 top-0 w-[min(24rem,calc(100vw-3rem))] rounded-lg border bg-card p-3 shadow-xl" role="dialog" aria-label={t("공격 기법 선택")}>
    <div className="flex items-start justify-between gap-2"><div className="min-w-0"><strong className="text-sm">{t("공격 기법 선택")}</strong>{source && target && <span className="mt-0.5 block truncate text-xs text-muted-foreground">{source.name} → {target.name}</span>}</div><Button variant="ghost" size="icon" aria-label={t("공격 기법 선택 닫기")} onClick={onClose}><X /></Button></div>
    <div className="mt-2 flex gap-1 rounded-lg bg-muted p-1" role="group" aria-label={t("공격 기법 찾는 방법")}>
      <Button size="sm" variant={mode === "browse" ? "secondary" : "ghost"} aria-pressed={mode === "browse"} className="flex-1 border-0 shadow-none" onClick={() => setMode("browse")}><Tag />{t("목록")}</Button>
      <Button size="sm" variant={mode === "search" ? "secondary" : "ghost"} aria-pressed={mode === "search"} className="flex-1 border-0 shadow-none" onClick={() => setMode("search")}><Search />{t("검색")}</Button>
    </div>
    {mode === "search" && <Input className="mt-2" autoFocus value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("공격 기법 이름, XSS, ID 검색")} aria-label={t("공격 기법 검색")} />}
    <div className="mt-2 max-h-64 space-y-1 overflow-y-auto">
      <button type="button" className="flex w-full items-center gap-2 rounded-md border-0 px-2 py-2 text-left text-xs shadow-none hover:bg-accent" onClick={() => { onChoose(""); onClose(); }}>{t("공격 기법 미지정")}</button>
      {matches.map((item) => { const Icon = /injection|xss|xxe|command/.test(item.id) ? Braces : /authorization|credential|jwt|csrf/.test(item.id) ? Shield : Tag; const recommended = isRecommended(item); return <button type="button" key={item.id} className={`flex w-full items-center gap-2 rounded-md border-0 px-2 py-2 text-left shadow-none hover:bg-accent ${selected === item.id ? "bg-primary/5 text-primary" : ""}`} onClick={() => { onChoose(item.id); onClose(); }}><span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary"><Icon className="size-3.5" /></span><span className="min-w-0 flex-1"><span className="flex items-center gap-1"><span className="min-w-0 truncate text-xs font-semibold">{builderText(item.label)}</span>{recommended && <span className="shrink-0 rounded-full bg-primary/10 px-1.5 py-0.5 text-xs font-medium text-primary">{t("추천")}</span>}</span><span className="block truncate text-xs text-muted-foreground">{item.id}</span></span>{selected === item.id && <Check className="size-4 shrink-0" />}</button>; })}
      {matches.length === 0 && <p className="px-2 py-3 text-center text-xs text-muted-foreground">{t("일치하는 기법이 없습니다.")}</p>}
    </div>
  </div>;
}
