import { useEffect, useMemo, useRef, useState } from "react";
import { api, type ToolKind, type ToolMeta, type ToolStats } from "@/api/client";
import { PAGE_BODY, SEARCH_WIDTH, Toolbar, listCount } from "@/components/layout/PageHeader";
import { Blankslate } from "@/components/ui/blankslate";
import { Field } from "@/components/ui/field";
import { Sheet } from "@/components/ui/sheet";
import { Button, Message, Search, Select, Switch, Text, TextArea, WaitSpinner } from "@/components/ui/kit";
import { RefreshCw } from "lucide-react";
import { ToolIcon } from "./ToolIcon";
import { t, msg } from "@/i18n";
import { ALL_ENVIRONMENTS, useEnvironment } from "../../app/environment";

const CATEGORY_LABEL: Record<string, string> = {
  scripting: msg("스크립팅"),
  http: msg("HTTP"),
  shell: msg("셸"),
  recon: msg("정찰"),
  kali: msg("보안 도구"),
};
const KIND_LABEL: Record<ToolKind, string> = {
  command: msg("명령"),
  script: msg("스크립트"),
  http: msg("HTTP 요청"),
};
const NAME_PATTERN = /^[a-z0-9][a-z0-9._+-]{0,31}$/;

function usage(stats?: ToolStats) {
  if (!stats || stats.total_calls === 0) return "";
  const rate = Math.round(((stats.success + stats.other) / stats.total_calls) * 100);
  return t("{calls}회 · 성공 {rate}%", { calls: stats.total_calls, rate });
}

/** One card of the grid: the tool's mark and name, what it does in two lines, and along the foot whether the agent may use it and how it has gone. */
function ToolCard({ tool, stats, onOpen }: { tool: ToolMeta; stats?: ToolStats; onOpen: () => void }) {
  const enabled = tool.enabled !== false;
  const category = tool.category ? t(CATEGORY_LABEL[tool.category] ?? tool.category) : tool.kind ? t(KIND_LABEL[tool.kind]) : "";
  const description = tool.description && tool.description.trim().toLowerCase() !== `${tool.name} attacker tool`.toLowerCase() ? tool.description : "";
  const used = usage(stats);
  return (
    <button type="button" onClick={onOpen} className="flex min-h-[6.5rem] flex-col gap-3 rounded-lg border border-border bg-card p-4 text-left shadow-none outline-none transition-colors hover:border-foreground/30 focus-visible:ring-2 focus-visible:ring-ring">
      <div className="flex items-center gap-3">
        <ToolIcon name={tool.name} category={tool.category} kind={tool.kind} />
        <div className="min-w-0">
          <div className="flex items-baseline gap-2">
            <span className="truncate font-mono text-sm font-medium">{tool.name}</span>
            {!tool.builtin && <span className="shrink-0 text-xs text-muted-foreground">{t("커스텀")}</span>}
          </div>
          {category && <div className="truncate text-xs text-muted-foreground">{category}</div>}
        </div>
      </div>
      {/* The catalogue's stock line ("nmap attacker tool") only repeats the name above, so a tool without a description of its own shows none. */}
      {description && <p className="m-0 line-clamp-2 text-sm leading-snug text-muted-foreground">{description}</p>}
      <div className="mt-auto flex items-center gap-2 text-xs text-muted-foreground">
        <i className={enabled ? "size-2 rounded-full bg-foreground" : "size-2 rounded-full border border-muted-foreground"} aria-hidden />
        <span className={enabled ? "text-foreground" : undefined}>{enabled ? t("활성") : t("비활성")}</span>
        {used && <span className="ml-auto tabular-nums">{used}</span>}
      </div>
    </button>
  );
}

function ToolSheet({ tool, stats, workerOnly, onClose, onToggle, onDelete }: { tool: ToolMeta; stats?: ToolStats; workerOnly: boolean; onClose: () => void; onToggle: (enabled: boolean) => void; onDelete?: () => void }) {
  const enabled = tool.enabled !== false;
  const spec = tool.exec && Object.keys(tool.exec).length ? JSON.stringify(tool.exec, null, 2) : "";
  const kind = tool.builtin ? t("기본") : `${t("커스텀")} · ${tool.kind ? t(KIND_LABEL[tool.kind]) : t("명령")}`;
  const category = tool.category ? t(CATEGORY_LABEL[tool.category] ?? tool.category) : "";
  const figures: Array<[string, number]> = [
    [t("사용한 Run"), stats?.runs_used ?? 0],
    [t("호출"), stats?.total_calls ?? 0],
    [t("성공"), stats?.success ?? 0],
    [t("실패"), (stats?.error ?? 0) + (stats?.spawn_failed ?? 0)],
  ];
  return (
    <Sheet open onClose={onClose} title={tool.name} className="max-w-md">
      <div className="flex flex-col gap-5">
        <div className="flex items-start gap-3">
          <ToolIcon name={tool.name} category={tool.category} kind={tool.kind} size={40} />
          <div className="min-w-0">
            <p className="m-0 text-sm">{tool.description || t("등록된 설명이 없습니다.")}</p>
            <p className="m-0 mt-1 text-xs text-muted-foreground">{[kind, category].filter(Boolean).join(" · ")}</p>
          </div>
        </div>
        <div className="flex items-center justify-between rounded-lg border border-border px-3 py-2.5">
          <span className="text-sm">{workerOnly ? "이 환경에 저장된 선택" : enabled ? t("에이전트가 사용할 수 있음") : t("에이전트가 사용할 수 없음")}</span>
          <Switch selected={enabled} appearance="toggle" onClick={() => onToggle(!enabled)}>{enabled ? t("활성") : t("비활성")}</Switch>
        </div>
        {workerOnly && <p className="m-0 text-xs text-muted-foreground">현재 벤치마크 worker는 도구 선택 요청을 지원하지 않아 이 설정이 Run에 전달되지 않습니다.</p>}
        {!workerOnly && <dl className="m-0 grid grid-cols-4 divide-x divide-border rounded-lg border border-border">
          {figures.map(([label, value]) => (<div key={label} className="px-3 py-2.5"><dt className="text-xs text-muted-foreground">{label}</dt><dd className="m-0 mt-0.5 text-base tabular-nums">{value}</dd></div>))}
        </dl>}
        {spec && <div><p className="m-0 mb-1.5 text-xs text-muted-foreground">{t("실행 정보")}</p><pre className="m-0 max-h-72 overflow-auto rounded-md border border-border bg-muted p-3 font-mono text-xs">{spec}</pre></div>}
        {onDelete && <div className="border-t border-border pt-4"><Button appearance="destructive" label={t("도구 삭제")} onClick={onDelete} /></div>}
      </div>
    </Sheet>
  );
}

type Draft = { name: string; description: string; kind: ToolKind; command: string; code: string; method: string; url: string; headers: string; body: string };
const EMPTY: Draft = { name: "", description: "", kind: "command", command: "", code: "", method: "GET", url: "", headers: "", body: "" };

/** Registering a tool as artex does: what it is called, how it runs (a command template, a script, or an HTTP request), and what it needs. */
function AddSheet({ onClose, onCreated }: { onClose: () => void; onCreated: (tool: ToolMeta) => void }) {
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft((current) => ({ ...current, [key]: value }));
  const text = (key: keyof Draft) => (_event: unknown, change: { value: string }) => set(key, change.value as never);
  const name = draft.name.trim().toLowerCase();
  const primary = draft.kind === "command" ? draft.command : draft.kind === "script" ? draft.code : draft.url;
  const valid = NAME_PATTERN.test(name) && primary.trim() !== "";

  const headersProblem = (() => {
    if (draft.kind !== "http" || !draft.headers.trim()) return "";
    try {
      const parsed: unknown = JSON.parse(draft.headers);
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? "" : t("헤더는 JSON 객체여야 합니다.");
    } catch {
      return t("헤더가 올바른 JSON이 아닙니다.");
    }
  })();

  const save = async () => {
    if (!valid || busy || headersProblem) return;
    setBusy(true); setError("");
    const exec: Record<string, unknown> = draft.kind === "command" ? { command: draft.command.trim() }
      : draft.kind === "script" ? { code: draft.code }
      : { method: draft.method, url: draft.url.trim(), ...(draft.headers.trim() ? { headers: JSON.parse(draft.headers) } : {}), ...(draft.body.trim() ? { body: draft.body } : {}) };
    try {
      onCreated(await api.createTool({ name, description: draft.description.trim() || undefined, kind: draft.kind, exec }));
      onClose();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : t("도구 등록에 실패했습니다."));
    } finally { setBusy(false); }
  };

  const plain = "placeholder:text-muted-foreground/50 focus-visible:ring-1";
  const code = `font-mono text-xs ${plain}`;
  return (
    <Sheet open onClose={onClose} title={t("도구 추가")} bodyClassName="flex min-h-[calc(100dvh-3.25rem)] flex-col p-0">
      <div className="flex flex-1 flex-col gap-4 p-5">
        <Field label={t("이름")} required hint={t("소문자, 숫자, . _ + - 만 쓸 수 있습니다.")}>
          <Text value={draft.name} className={code} placeholder="ffuf" onChange={text("name")} />
        </Field>
        <Field label={t("설명")}>
          <TextArea rowsMin={2} className={`min-h-0 ${plain}`} value={draft.description} placeholder={t("이 도구가 하는 일")} onChange={text("description")} />
        </Field>
        <Field label={t("실행 방식")} required>
          <Select value={draft.kind} onChange={(_event: unknown, change: { value?: string | number | boolean }) => set("kind", String(change.value) as ToolKind)}>
            {(Object.keys(KIND_LABEL) as ToolKind[]).map((kind) => <Select.Option key={kind} value={kind} label={t(KIND_LABEL[kind])} />)}
          </Select>
        </Field>
        {draft.kind === "command" && (
          <Field label={t("명령 템플릿")} required hint={<><span className="block">{t("값은 {token}으로 쓰고 이름=값 인자로 호출합니다.", { token: "{이름}" })}</span><span className="block">{t("실행 파일이 없으면 에이전트가 attacker 컨테이너에 설치한 뒤 사용합니다.")}</span></>}>
            <TextArea rowsMin={3} className={`min-h-0 ${code}`} value={draft.command} placeholder="ffuf -u {url}/FUZZ -w {wordlist}" onChange={text("command")} />
          </Field>
        )}
        {draft.kind === "script" && (
          <Field label={t("스크립트")} required>
            <TextArea rowsMin={8} className={`min-h-0 ${code}`} value={draft.code} placeholder={"import sys\nprint(sys.argv[1])"} onChange={text("code")} />
          </Field>
        )}
        {draft.kind === "http" && (
          <>
            <div className="grid grid-cols-[8rem_minmax(0,1fr)] gap-3">
              <Field label={t("메서드")}>
                <Select value={draft.method} onChange={(_event: unknown, change: { value?: string | number | boolean }) => set("method", String(change.value))}>
                  {["GET", "POST", "PUT", "PATCH", "DELETE"].map((method) => <Select.Option key={method} value={method} label={method} />)}
                </Select>
              </Field>
              <Field label="URL" required><Text value={draft.url} className={code} placeholder="https://api.example.com/v1/{id}" onChange={text("url")} /></Field>
            </div>
            <Field label={t("헤더")} hint={headersProblem || t("JSON 객체")}>
              <TextArea rowsMin={2} className={`min-h-0 ${code}`} value={draft.headers} placeholder={'{"Authorization": "Bearer {token}"}'} onChange={text("headers")} />
            </Field>
            <Field label={t("본문")}><TextArea rowsMin={3} className={`min-h-0 ${code}`} value={draft.body} onChange={text("body")} /></Field>
          </>
        )}
        {error && <Message type="error">{error}</Message>}
      </div>
      <div className="sticky bottom-0 mt-auto flex shrink-0 justify-end gap-2 border-t border-border bg-background px-5 py-3">
        <Button appearance="secondary" label={t("취소")} onClick={onClose} />
        <Button appearance={valid && !headersProblem ? "primary" : "secondary"} label={t("등록")} disabled={!valid || busy || Boolean(headersProblem)} onClick={() => void save()} />
      </div>
    </Sheet>
  );
}

export function ToolCatalogPage() {
  const { environment, benchmarkKind, metadataReady } = useEnvironment();
  const selectedEnvironment = environment && environment !== ALL_ENVIRONMENTS ? environment : null;
  const requestId = useRef(0);
  const [builtin, setBuiltin] = useState<ToolMeta[]>([]);
  const [custom, setCustom] = useState<ToolMeta[]>([]);
  const [statsMap, setStatsMap] = useState<Record<string, ToolStats>>({});
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [section, setSection] = useState<"all" | "builtin" | "custom">("all");
  const [category, setCategory] = useState("all");
  const [adding, setAdding] = useState(false);
  const [openName, setOpenName] = useState<string | null>(null);
  const [error, setError] = useState("");

  // Without an environment the catalog is the default for every environment; an environment may override it for itself.
  const load = async () => {
    const currentRequest = ++requestId.current;
    setLoading(true);
    try {
      const [tools, stats] = await Promise.all([api.getTools(selectedEnvironment ?? undefined), api.getToolStats(selectedEnvironment ?? undefined).catch(() => ({ per_tool: {}, runs_scanned: 0 }))]);
      if (currentRequest !== requestId.current) return;
      setBuiltin(tools.builtin); setCustom(tools.custom); setStatsMap(stats.per_tool);
    } catch (failure) {
      if (currentRequest === requestId.current) setError(failure instanceof Error ? failure.message : "도구 목록을 불러오지 못했습니다.");
    } finally { if (currentRequest === requestId.current) setLoading(false); }
  };
  useEffect(() => {
    requestId.current += 1;
    setBuiltin([]); setCustom([]); setOpenName(null);
    if (metadataReady) void load();
  }, [metadataReady, selectedEnvironment]);

  const all = useMemo(() => [...builtin, ...custom], [builtin, custom]);
  const categories = useMemo(() => [...new Set(all.map((tool) => tool.category).filter(Boolean) as string[])], [all]);
  const filtered = useMemo(() => all.filter((tool) => {
    const term = query.trim().toLowerCase();
    return (!term || [tool.name, tool.description, tool.category].some((value) => value?.toLowerCase().includes(term)))
      && (section === "all" || section === (tool.builtin ? "builtin" : "custom"))
      && (category === "all" || tool.category === category);
  }), [all, query, section, category]);
  const open = all.find((tool) => tool.name === openName);

  const updateTool = (name: string, enabled: boolean) => {
    const update = (items: ToolMeta[]) => items.map((tool) => tool.name === name ? { ...tool, enabled } : tool);
    setBuiltin(update); setCustom(update);
  };
  const toggle = async (name: string, enabled: boolean) => {
    setError("");
    updateTool(name, enabled);
    try { await api.setToolEnabled(name, enabled, selectedEnvironment ?? undefined); } catch (failure) {
      updateTool(name, !enabled);
      setError(failure instanceof Error ? failure.message : t("도구 활성 상태를 저장하지 못했습니다."));
    }
  };
  const remove = async (name: string) => { await api.deleteTool(name); setCustom((items) => items.filter((tool) => tool.name !== name)); setOpenName(null); };

  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("도구 카탈로그")}>
      <div className={`${PAGE_BODY} gap-3`}>
        {error && <Message type="error">{error}</Message>}
        <Toolbar
          count={listCount(filtered.length, all.length)}
          filter={{ label: t("도구 구분"), value: section, onChange: setSection, options: custom.length === 0 && section === "all" ? [{ value: "all", label: t("전체"), count: all.length }] : [{ value: "all", label: t("전체"), count: all.length }, { value: "builtin", label: t("기본"), count: builtin.length }, { value: "custom", label: t("커스텀"), count: custom.length }] }}
          actions={<>
            <Button appearance="subtle" aria-label={t("새로 고침")} title={t("새로 고침")} disabled={loading} onClick={() => void load()}><RefreshCw className="size-4" strokeWidth={1.5} aria-hidden /></Button>
            <Button appearance="primary" label={t("도구 추가")} onClick={() => setAdding(true)} />
          </>}
        >
          <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("도구 검색")} style={{ width: SEARCH_WIDTH, flex: "none" }} />
          <Select inline value={category} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setCategory(String(change.value))} style={{ width: 170, flex: "none" }}>
            <Select.Option value="all" label={t("모든 분류")} />
            {categories.map((item) => <Select.Option key={item} value={item} label={CATEGORY_LABEL[item] ? t(CATEGORY_LABEL[item]) : item} />)}
          </Select>
        </Toolbar>
        <p className="m-0 text-xs text-muted-foreground">{selectedEnvironment ? t("이 환경에서만 켜고 끕니다. 바꾸지 않은 도구는 기본 설정을 따릅니다.") : t("환경을 고르지 않으면 모든 환경의 기본 설정으로 저장됩니다.")}</p>
        {benchmarkKind && <p className="m-0 text-xs text-muted-foreground">{t("이 환경의 도구 선택은 별도로 저장됩니다. 현재 벤치마크 worker는 도구 선택 요청을 지원하지 않아 실행에는 적용되지 않습니다.")}</p>}

        {!metadataReady || loading ? <WaitSpinner size="large" />
          : filtered.length === 0 ? <Blankslate title={t("조건에 맞는 도구가 없습니다")} />
          : (
            <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(16rem, 1fr))" }}>
              {filtered.map((tool) => <ToolCard key={tool.name} tool={tool} stats={benchmarkKind ? undefined : statsMap[tool.name]} onOpen={() => setOpenName(tool.name)} />)}
            </div>
          )}
      </div>

      {open && <ToolSheet tool={open} stats={benchmarkKind ? undefined : statsMap[open.name]} workerOnly={Boolean(benchmarkKind)} onClose={() => setOpenName(null)} onToggle={(value) => void toggle(open.name, value)} onDelete={!open.builtin ? () => void remove(open.name) : undefined} />}
      {adding && <AddSheet onClose={() => setAdding(false)} onCreated={(tool) => setCustom((items) => [...items, tool])} />}
    </main>
  );
}
