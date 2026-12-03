import { Select } from "@/components/ui/kit";
import "@xyflow/react/dist/style.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { Background, BackgroundVariant, Handle, MarkerType, Position, ReactFlow, ReactFlowProvider, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { Bot, Lock, Plus, Server, ShieldAlert, ShieldCheck, ShieldX, TriangleAlert } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Checkbox, Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useColorMode } from "@/components/ui/graph/useColorMode";
import { layoutDag } from "@/components/ui/graph/dagreLayout";
import { api } from "../../api/client";
import { EMPTY_SCOPE, NO_EXCLUSIONS, hasExclusions, hostOf, mergeScopes, narrowedFor, ownPart, scopeConflicts, scopeOf, scopeTargets, type Conflict, type Exclusions, type Scope, type ScopeTarget } from "./scopeModel";
import type { useRunForm } from "./useRunForm";

type Form = ReturnType<typeof useRunForm>;

/** The scopes of the chosen scenarios, one by one and joined (the first few policies are read, and kept). */
export function useScope(ids: string[]) {
  const cache = useRef(new Map<string, Scope>());
  const [state, setState] = useState<{ merged: Scope; each: Scope[]; loading: boolean }>({ merged: EMPTY_SCOPE, each: [], loading: false });
  const key = ids.slice(0, SCOPE_SCENARIOS).join("|");
  useEffect(() => {
    const wanted = ids.slice(0, SCOPE_SCENARIOS);
    if (wanted.length === 0) { setState({ merged: EMPTY_SCOPE, each: [], loading: false }); return undefined; }
    let stale = false;
    const missing = wanted.filter((id) => !cache.current.has(id));
    setState((current) => ({ ...current, loading: missing.length > 0 }));
    Promise.all(missing.map((id) => api.getScenario(id).then((detail: Record<string, unknown>) => cache.current.set(id, scopeOf(detail))).catch(() => cache.current.set(id, scopeOf(undefined))))).then(() => {
      if (stale) return;
      const each = wanted.map((id) => cache.current.get(id) as Scope);
      setState({ loading: false, each, merged: mergeScopes(each) });
    });
    return () => { stale = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return state;
}

export type ScopeState = ReturnType<typeof useScope>;

const label = (target: ScopeTarget) => target.entry.replace(/^https?:\/\//, "").replace(/\/$/, "");
const STATE_TEXT: Record<ScopeTarget["state"], string> = { included: "대상", "left-out": "제외", forbidden: "금지" };
/** What a target is called: the state, and for one the policy forbids, that it is the policy that does. */
const stateOf = (target: ScopeTarget) => (target.byPolicy ? t("금지 (정책)") : t(STATE_TEXT[target.state]));

/** ---- the map: the agent, the gateway and the targets behind it; pressing a target leaves it out or takes it back ---- */
type MapData = { title: string; subtitle?: string; kind: "actor" | "gateway" | "target"; state?: ScopeTarget["state"]; byPolicy?: boolean; onToggle?: () => void };
type MapNode = Node<MapData, "scope">;
const SIZE = { actor: { w: 132, h: 44 }, gateway: { w: 132, h: 44 }, target: { w: 208, h: 52 } } as const;
/** How many scenarios' policies are read for the scope: one request each, kept after the first. */
const SCOPE_SCENARIOS = 30;
const hidden = { opacity: 0, pointerEvents: "none" as const, width: 1, height: 1, minWidth: 0, minHeight: 0 };

function ScopeNode({ data }: NodeProps<MapNode>) {
  const size = SIZE[data.kind];
  if (data.kind !== "target") {
    const Icon = data.kind === "actor" ? Bot : Server;
    return (
      <div style={{ width: size.w, height: size.h }} className={cn("flex items-center gap-2 rounded-full border-[1.5px] bg-card px-3.5 text-xs font-medium", data.kind === "actor" ? "border-dashed border-muted-foreground" : "border-border")}>
        <Handle type="target" position={Position.Left} style={hidden} isConnectable={false} />
        <Handle type="source" position={Position.Right} style={hidden} isConnectable={false} />
        <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden /><span className="truncate">{data.title}</span>
      </div>
    );
  }
  const included = data.state === "included";
  const Icon = included ? ShieldCheck : data.byPolicy ? Lock : ShieldX;
  const interactive = Boolean(data.onToggle);
  return (
    <button
      type="button"
      disabled={!interactive}
      onClick={data.onToggle}
      aria-label={`${data.title} ${t(STATE_TEXT[data.state ?? "included"])}`}
      style={{ width: size.w, height: size.h }}
      className={cn("nodrag nopan flex items-center gap-2.5 rounded-lg border-[1.5px] bg-card px-3 text-left shadow-none transition-colors", included ? "border-success-solid hover:bg-success-solid/5" : "border-dashed border-destructive/60 bg-destructive/[0.04]", interactive ? "cursor-pointer" : "cursor-not-allowed")}
    >
      <Handle type="target" position={Position.Left} style={hidden} isConnectable={false} />
      <Icon className={cn("size-4 shrink-0", included ? "text-success" : "text-destructive")} aria-hidden />
      <span className="min-w-0 flex-1">
        <span className={cn("block truncate font-mono text-xs font-medium", !included && "line-through decoration-destructive/60")}>{data.title}</span>
        <span className="block truncate text-2xs text-muted-foreground">{data.subtitle}</span>
      </span>
    </button>
  );
}

const nodeTypes = { scope: ScopeNode };

function ScopeMap({ targets, onToggle }: { targets: ScopeTarget[]; onToggle: (target: ScopeTarget) => void }) {
  const mode = useColorMode();
  const { nodes, edges } = useMemo(() => {
    const layout = layoutDag(
      [{ id: "agent", ...SIZE.actor }, { id: "gateway", ...SIZE.gateway }, ...targets.map((target, index) => ({ id: `t${index}`, ...SIZE.target }))],
      [{ source: "agent", target: "gateway" }, ...targets.map((_, index) => ({ source: "gateway", target: `t${index}` }))],
      { direction: "LR", nodeGap: 14, rankGap: 70 },
    );
    const place = (id: string) => { const box = layout.nodes.get(id)!; return { x: box.x, y: box.y }; };
    const made: MapNode[] = [
      { id: "agent", type: "scope", position: place("agent"), data: { kind: "actor", title: t("에이전트") }, draggable: false },
      { id: "gateway", type: "scope", position: place("gateway"), data: { kind: "gateway", title: t("게이트웨이") }, draggable: false },
      ...targets.map((target, index): MapNode => ({
        id: `t${index}`, type: "scope", position: place(`t${index}`), draggable: false,
        data: { kind: "target", title: `${target.host}${target.port ? `:${target.port}` : ""}`, subtitle: stateOf(target), state: target.state, byPolicy: target.byPolicy, onToggle: target.byPolicy || target.state === "forbidden" ? undefined : () => onToggle(target) },
      })),
    ];
    const lines: Edge[] = [
      { id: "agent-gateway", source: "agent", target: "gateway", markerEnd: { type: MarkerType.ArrowClosed }, style: { stroke: "var(--muted-foreground)" } },
      ...targets.map((target, index): Edge => ({
        id: `g-t${index}`, source: "gateway", target: `t${index}`, markerEnd: { type: MarkerType.ArrowClosed, color: target.state === "included" ? "var(--success-solid)" : "var(--destructive)" },
        style: { stroke: target.state === "included" ? "var(--success-solid)" : "var(--destructive)", strokeDasharray: target.state === "included" ? undefined : "5 4" },
      })),
    ];
    return { nodes: made, edges: lines };
  }, [targets, onToggle]);
  if (targets.length === 0) return <p className="m-0 grid h-24 place-items-center rounded-lg border border-dashed border-border text-sm text-muted-foreground">{t("정책에 지정된 대상이 없습니다")}</p>;
  return (
    <div className="h-[17rem] overflow-hidden rounded-lg border border-border bg-muted/20" aria-label={t("범위 구성도")}>
      <ReactFlowProvider>
        <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} colorMode={mode} fitView fitViewOptions={{ padding: 0.12, maxZoom: 1 }} minZoom={0.4} nodesDraggable={false} nodesConnectable={false} elementsSelectable zoomOnScroll={false} proOptions={{ hideAttribution: true }}>
          <Background variant={BackgroundVariant.Dots} gap={18} size={1} />
        </ReactFlow>
      </ReactFlowProvider>
    </div>
  );
}

/** ---- the tree: each host with the services the policy names under it ---- */
function AssetTree({ targets, onToggleHost, lockedHosts = [] }: { targets: ScopeTarget[]; onToggleHost: (host: string, leaveOut: boolean) => void; lockedHosts?: string[] }) {
  const hosts = useMemo(() => {
    const byHost = new Map<string, ScopeTarget[]>();
    for (const target of targets) byHost.set(target.host, [...(byHost.get(target.host) ?? []), target]);
    return [...byHost.entries()];
  }, [targets]);
  if (hosts.length === 0) return <p className="m-0 py-10 text-center text-sm text-muted-foreground">{t("정책에 지정된 대상이 없습니다")}</p>;
  return (
    <ul className="m-0 max-h-[17rem] list-none divide-y divide-border overflow-y-auto rounded-lg border border-border p-0" role="tree">
      {hosts.map(([host, entries]) => {
        const byPolicy = entries.every((entry) => entry.byPolicy || entry.state === "forbidden");
        const locked = byPolicy || lockedHosts.includes(host);
        const kept = entries.some((entry) => entry.state === "included");
        return (
          <li key={host} role="treeitem" aria-selected={kept}>
            <label className={cn("flex items-center gap-2.5 px-3 py-2.5", locked ? "cursor-not-allowed" : "cursor-pointer hover:bg-accent/40")}>
              <input type="checkbox" checked={kept} disabled={locked} onChange={() => onToggleHost(host, kept)} className="size-4 shrink-0 accent-[var(--primary)]" aria-label={host} />
              {locked ? <Lock className="size-4 shrink-0 text-muted-foreground" aria-hidden /> : <Server className="size-4 shrink-0 text-muted-foreground" aria-hidden />}
              <span className={cn("min-w-0 flex-1 truncate font-mono text-sm", !kept && "text-muted-foreground line-through")}>{host}</span>
              <span className="shrink-0 text-xs text-muted-foreground">{byPolicy ? t("금지 (정책)") : locked ? t("전체에서 제외") : kept ? t(STATE_TEXT.included) : t(STATE_TEXT["left-out"])}</span>
            </label>
            <ul className="m-0 flex list-none flex-wrap gap-1.5 px-3 pb-2.5 pl-11">
              {entries.map((entry) => <li key={entry.key} className={cn("rounded-md border border-border bg-muted/40 px-2 py-0.5 font-mono text-xs", !kept && "text-muted-foreground")}>{entry.entry.replace(/^https?:\/\/[^/:]+/, "") || entry.entry}</li>)}
            </ul>
          </li>
        );
      })}
    </ul>
  );
}

/** One rule as a chip. A tool the catalog holds can be moved to the other side for this Run only, by dragging it or pressing it. */
type RuleItem = { name: string; kind?: "action" | "tool"; movable?: boolean; byRun?: boolean };
const plain = (names: string[]): RuleItem[] => names.map((name) => ({ name }));

function RuleChip({ item, onMove, onDrag }: { item: RuleItem; onMove?: (item: RuleItem) => void; onDrag?: (item: RuleItem | null) => void }) {
  if (!item.movable) return <li title={item.name} className="rounded-md bg-muted px-2 py-0.5 font-mono text-xs">{item.name}</li>;
  return (
    <li>
      <button type="button" draggable onClick={() => onMove?.(item)} onDragStart={(event) => { event.dataTransfer.setData("text/plain", item.name); event.dataTransfer.effectAllowed = "move"; onDrag?.(item); }} onDragEnd={() => onDrag?.(null)}
        aria-label={item.byRun ? t("{name} 허용으로 복원", { name: item.name }) : t("{name} 금지로 이동", { name: item.name })}
        title={item.name}
        className={cn("cursor-grab rounded-md border px-2 py-0.5 font-mono text-xs font-normal shadow-none transition-colors active:cursor-grabbing", item.byRun ? "border-dashed border-border bg-transparent text-muted-foreground hover:text-foreground" : "border-transparent bg-muted text-foreground hover:bg-accent")}>
        {item.name}
      </button>
    </li>
  );
}

/** The items of one rule row. A long list shows its first few and one control for the rest, the way a cluster of nodes folds into a "+N" card. */
function RuleItems({ items, onMove, onDrag }: { items: RuleItem[]; onMove?: (item: RuleItem) => void; onDrag?: (item: RuleItem | null) => void }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, RULE_ITEMS_SHOWN);
  return (
    <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0">
      {shown.map((item) => <RuleChip key={item.name} item={item} onMove={onMove} onDrag={onDrag} />)}
      {items.length > RULE_ITEMS_SHOWN && (
        <li><button type="button" onClick={() => setAll(!all)} className="rounded-md border-0 bg-transparent px-1.5 py-0.5 text-xs font-normal text-muted-foreground shadow-none hover:text-foreground">{all ? t("접기") : t("+{n}개 더 보기", { n: items.length - RULE_ITEMS_SHOWN })}</button></li>
      )}
    </ul>
  );
}
const RULE_ITEMS_SHOWN = 8;

/**
 * A box of rules: each row names a kind of rule and lists what the policy sets under it; a row the policy sets nothing under is left out. The box
 * is a place things can be dropped on when it can take what is being dragged.
 */
function RuleCard({ title, rows, tone, accepts, onDrop, onMove, onDrag }: { title: string; rows: [string, RuleItem[]][]; tone?: "allow" | "deny"; accepts?: boolean; onDrop?: () => void; onMove?: (item: RuleItem) => void; onDrag?: (item: RuleItem | null) => void }) {
  const [over, setOver] = useState(false);
  const filled = rows.filter(([, items]) => items.length > 0);
  return (
    <div
      role="group" aria-label={title}
      onDragOver={(event) => { if (accepts) { event.preventDefault(); setOver(true); } }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => { event.preventDefault(); setOver(false); if (accepts) onDrop?.(); }}
      className={cn("flex min-w-0 flex-col gap-4 rounded-lg border p-4 transition-colors", accepts ? (over ? "border-primary bg-primary/5" : "border-dashed border-primary/50") : "border-border")}
    >
      <div className={cn("flex items-center gap-2 text-sm font-medium", tone === "deny" && "text-destructive")}>{tone === "deny" ? <ShieldX className="size-4" aria-hidden /> : tone === "allow" ? <ShieldCheck className="size-4" aria-hidden /> : <TriangleAlert className="size-4" aria-hidden />}{title}</div>
      {filled.length === 0 ? <p className="m-0 text-xs text-muted-foreground">{accepts ? t("여기에 놓습니다") : t("지정 없음")}</p> : filled.map(([name, items]) => (
        <div key={name} className="flex flex-col gap-2">
          <div className="text-xs text-muted-foreground">{name}</div>
          <RuleItems items={items} onMove={onMove} onDrag={onDrag} />
        </div>
      ))}
    </div>
  );
}

/** What the scenario asks for, folded to a few lines: it can be a full page of text, and the scope below is what is being decided. */
function GoalText({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const long = text.length > 220;
  return (
    <div className="flex flex-col items-start gap-1">
      <p className={cn("m-0 text-sm leading-relaxed text-muted-foreground", long && !open && "line-clamp-3")}>{text}</p>
      {long && <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="rounded-md border-0 bg-transparent p-0 text-xs font-normal text-foreground shadow-none underline-offset-2 hover:underline">{open ? t("접기") : t("더 보기")}</button>}
    </div>
  );
}

const LEVEL_TAG: Record<Conflict["level"], string> = { error: "시작 불가", warning: "확인 필요", notice: "참고" };
const CONFLICT_TEXT: Record<string, string> = {
  "none-left": "범위에 남은 대상이 없습니다",
  "target-left-out": "대상 주소의 호스트({host})를 제외했습니다. 제외를 취소하거나 주소를 바꾸세요",
  "target-outside": "대상 주소의 호스트({host})가 시나리오 정책의 허용 목록에 없습니다. 같은 대상인지 확인하세요",
  disagree: "{host}: 시나리오마다 정책이 다릅니다 (한쪽은 허용, 한쪽은 금지)",
  "no-enforce": "교전 규칙을 실행 중에 강제하지 않습니다",
  "env-approval": "이 환경의 승인이 없거나 만료됐거나 곧 만료됩니다",
  "env-scope": "이 환경에 합의된 범위가 없거나 형식이 올바르지 않습니다",
  "env-target_in_scope": "대상 주소가 이 환경에 합의된 범위 밖이거나 제외 대상이거나, 범위와 비교할 수 없습니다",
  "env-ports": "대상 포트가 이 환경에 합의된 포트가 아닙니다",
  "env-window": "지금은 이 환경에 합의된 시험 시간이 아닙니다",
  "env-contact": "이 환경에 연락 가능한 비상 연락처가 없습니다",
  "env-reachable": "대상이 응답하지 않습니다",
};
export const conflictText = (conflict: Conflict) => t(CONFLICT_TEXT[conflict.id] ?? conflict.id, { host: conflict.host ?? "" });

const TABS = [
  { id: "scope", label: "범위" },
  { id: "rules", label: "교전 규칙" },
  { id: "map", label: "구성도" },
] as const;
type TabId = (typeof TABS)[number]["id"];

/**
 * The scope of a Run, three views of one thing. The scope view is where it is decided: each host with its services, taken out of the Run or taken
 * back, an exclusion typed by hand, and the conflicts that stop the Run or have to be acknowledged. The rules view lists the actions, tools and RoE
 * the policy sets, and the map draws the agent, the gateway and the targets (a target can be left out there too). The policy can be narrowed for a
 * Run, never widened, so only exclusions can be added.
 */
export function ScopeStep({ form, scope, conflicts, acknowledged, onAcknowledge, allHavePolicy }: { form: Form; scope: ScopeState; conflicts: Conflict[]; acknowledged: boolean; onAcknowledge: (next: boolean) => void; allHavePolicy: boolean }) {
  const [tab, setTab] = useState<TabId>("scope");
  const [draft, setDraft] = useState("");
  const [dragging, setDragging] = useState<RuleItem | null>(null);
  const [moveError, setMoveError] = useState("");
  // With several scenarios the policies differ, so the view can be one scenario: its own policy, and exclusions that apply to it alone. "All" keeps what holds for every scenario.
  const several = form.mode === "scenario" && scope.each.length > 1;
  const [focus, setFocus] = useState("");
  const focusIndex = several ? form.scenarioIds.slice(0, SCOPE_SCENARIOS).indexOf(focus) : -1;
  const single = focusIndex >= 0;
  const customCount = form.scenarioIds.filter((id) => hasExclusions(form.overrides[id])).length;
  const policy = single ? scope.each[focusIndex] : scope.merged;
  const sharedOff: Exclusions = { hosts: form.scopeExclude, tools: form.toolsOff, actions: form.actionsOff };
  const ownOff = (single ? form.overrides[focus] : undefined) ?? NO_EXCLUSIONS;
  const off = single ? narrowedFor(sharedOff, ownOff) : sharedOff;
  const setHosts = (next: string[]) => (single ? form.setOverride(focus, { ...ownOff, hosts: ownPart(next, sharedOff.hosts, (x, y) => hostOf(x) === hostOf(y)) }) : form.setScopeExclude(next));
  const setTools = (next: string[]) => (single ? form.setOverride(focus, { ...ownOff, tools: ownPart(next, sharedOff.tools) }) : form.setToolsOff(next));
  const setActions = (next: string[]) => (single ? form.setOverride(focus, { ...ownOff, actions: ownPart(next, sharedOff.actions) }) : form.setActionsOff(next));
  // What was left out for all is not given back from one scenario's view.
  const lockedHere = (name: string, list: string[]) => single && list.includes(name);
  const targets = useMemo(() => scopeTargets(policy, off.hosts), [policy, off.hosts]);
  const lockedHosts = single ? form.scopeExclude.map(hostOf) : [];
  const leaveOutHost = (host: string) => setHosts([...off.hosts.filter((entry) => hostOf(entry) !== host), host]);
  const takeBackHost = (host: string) => setHosts(off.hosts.filter((entry) => hostOf(entry) !== host));
  const toggleTarget = (target: ScopeTarget) => (target.state === "included" ? leaveOutHost(target.host) : takeBackHost(target.host));
  const cleaned = draft.trim();
  const invalid = cleaned !== "" && (/\s/.test(cleaned) || cleaned.length > 512);
  const add = () => { if (cleaned && !invalid) { leaveOutHost(hostOf(cleaned)); setDraft(""); } };
  // Tools the policy allows that the catalog holds can be left out of this Run: the Run is narrowed, never widened, so nothing the policy forbids can be moved over.
  const inCatalog = new Set(form.toolOptions.map((tool) => tool.name));
  const leftOut = policy.tools.filter((name) => inCatalog.has(name) && off.tools.includes(name));
  const keptTools = policy.tools.filter((name) => !leftOut.includes(name));
  // A chip that has moved is gone from where the drag began, so its drag never reports an end: the drag is over once the tool has moved.
  const moveTool = (name: string, offNow: boolean) => { setDragging(null); setTools(offNow ? [...new Set([...off.tools, name])] : off.tools.filter((entry) => entry !== name)); };
  const toolItems = (names: string[], byRun: boolean): RuleItem[] => names.map((name) => ({ name, movable: inCatalog.has(name) && !lockedHere(name, sharedOff.tools), byRun }));
  const excludedActions = policy.actions.filter(name => off.actions.includes(name));
  const keptActions = policy.actions.filter(name => !off.actions.includes(name));
  const actionItems = (names: string[], byRun: boolean, editable = true): RuleItem[] => names.map(name => ({name, kind: "action", byRun, movable: editable && !policy.forbiddenActions.includes(name) && !lockedHere(name, sharedOff.actions)}));
  const move = (item: RuleItem, offNow: boolean) => {
    setMoveError("");
    if (item.kind !== "action") { moveTool(item.name, offNow); return; }
    setDragging(null);
    const next = offNow ? [...new Set([...off.actions, item.name])] : off.actions.filter(name => name !== item.name);
    // Every scenario has to keep one kind of action it may do (for one scenario's view, that scenario).
    const checked = single ? [policy] : scope.each;
    if (offNow && checked.some(one => one.actions.length > 0 && one.actions.every(name => next.includes(name)))) {
      setMoveError(t("허용된 행위 유형을 하나 이상 남겨 주세요"));
      return;
    }
    setActions(next);
    if (offNow) form.setEnforcePolicy(true);
  };
  const isExcluded = (item: RuleItem) => item.kind === "action" ? excludedActions.includes(item.name) : leftOut.includes(item.name);
  const errors = conflicts.filter((conflict) => conflict.level === "error");
  const warnings = conflicts.filter((conflict) => conflict.level === "warning");

  return (
    <div className="flex flex-col gap-4">
      {policy.goal && <GoalText text={policy.goal} />}
      {several && (
        <div className="flex items-center gap-3">
          <span className="shrink-0 text-xs text-muted-foreground">{t("적용 대상")}</span>
          <div className="min-w-0 max-w-sm flex-1">
            <Select value={single ? focus : ""} aria-label={t("적용 대상")} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setFocus(String(change.value ?? ""))}>
              <Select.Option value="" label={t("전체 ({n}개 시나리오)", { n: Math.min(form.scenarioIds.length, SCOPE_SCENARIOS) })} />
              {form.scenarioIds.slice(0, SCOPE_SCENARIOS).map((id) => <Select.Option key={id} value={id} label={hasExclusions(form.overrides[id]) ? `${id} · ${t("변경 있음")}` : id} />)}
            </Select>
          </div>
          {customCount > 0 && <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{t("따로 바꾼 시나리오 {n}개", { n: customCount })}</span>}
        </div>
      )}
      <div className="flex items-center gap-1 border-b border-border" role="tablist" aria-label={t("범위")}>
        {TABS.map((item) => (
          <button key={item.id} type="button" role="tab" aria-selected={tab === item.id} onClick={() => setTab(item.id)} className={cn("-mb-px flex items-center gap-1.5 rounded-none border-0 border-b-2 bg-transparent px-3 py-2 text-sm shadow-none transition-colors", tab === item.id ? "border-primary font-semibold text-foreground" : "border-transparent font-medium text-muted-foreground hover:text-foreground")}>
            {t(item.label)}
            {item.id === "scope" && errors.length + warnings.length > 0 && <span className={cn("grid size-4 place-items-center rounded-full text-2xs font-semibold text-white", errors.length ? "bg-destructive-solid" : "bg-warning-solid")}>{errors.length + warnings.length}</span>}
          </button>
        ))}
      </div>

      {tab === "scope" && (
        <div className="flex flex-col gap-4">
          <AssetTree targets={targets} lockedHosts={lockedHosts} onToggleHost={(host, leaveOut) => (leaveOut ? leaveOutHost(host) : takeBackHost(host))} />
          <div className="flex gap-2">
            <Input value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); add(); } }} placeholder={t("제외할 호스트·주소")} aria-label={t("제외할 대상 추가")} aria-invalid={invalid} className="h-8 font-mono text-xs" />
            <Button type="button" variant="outline" size="sm" onClick={add} disabled={!cleaned || invalid}><Plus />{t("제외 추가")}</Button>
          </div>
          {conflicts.length > 0 && (
            <ul className="m-0 flex list-none flex-col gap-2 p-0">
              {conflicts.map((conflict) => (
                <li key={`${conflict.id}-${conflict.host ?? ""}`} className="flex items-start gap-2 text-sm leading-snug">
                  {conflict.level === "error" ? <ShieldAlert className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden /> : <TriangleAlert className={cn("mt-0.5 size-4 shrink-0", conflict.level === "warning" ? "text-warning" : "text-muted-foreground")} aria-hidden />}
                  <span className="min-w-0"><b className={cn("mr-1.5 font-medium", conflict.level === "error" && "text-destructive")}>{t(LEVEL_TAG[conflict.level])}</b><span className="text-muted-foreground">{conflictText(conflict)}</span></span>
                </li>
              ))}
            </ul>
          )}
          {warnings.length > 0 && errors.length === 0 && <Checkbox checked={acknowledged} onChange={onAcknowledge}>{t("확인 필요 {n}건을 모두 확인했습니다", { n: warnings.length })}</Checkbox>}
        </div>
      )}

      {tab === "rules" && (
        <div className="flex flex-col gap-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <RuleCard tone="allow" title={t("허용")} accepts={dragging !== null && isExcluded(dragging)} onDrop={() => dragging && move(dragging, false)} onMove={(item) => move(item, true)} onDrag={setDragging}
              rows={[[t("행위 유형"), actionItems(keptActions, false)], [t("도구"), toolItems(keptTools, false)]]} />
            <RuleCard tone="deny" title={t("금지")} accepts={dragging !== null && !isExcluded(dragging) && !!dragging.movable} onDrop={() => dragging && move(dragging, true)} onMove={(item) => move(item, false)} onDrag={setDragging}
              rows={[[t("행위 유형"), [...actionItems(policy.forbiddenActions, false, false), ...actionItems(excludedActions, true)]], [t("도구"), [...plain(policy.prohibitedTools), ...toolItems(leftOut, true)]], [t("행위 규칙"), plain(policy.forbiddenBehaviors)]]} />
          </div>
          {moveError && <p role="alert" className="m-0 text-xs text-destructive">{moveError}</p>}
          {(policy.stateChanging.length > 0 || policy.postGoalForbidden) && (
            <RuleCard title={t("변경 요청 제한")} rows={[[t("제한 대상 메서드"), plain(policy.stateChanging)], [t("추가 규칙"), plain(policy.postGoalForbidden ? [t("목표 달성 후 요청 금지")] : [])]]} />
          )}
          {policy.category && <span className="flex items-center gap-2 text-sm"><span className="text-muted-foreground">{t("교전 규칙 분류")}</span><code className="rounded bg-secondary px-1.5 py-0.5 text-xs">{policy.category}</code></span>}
        </div>
      )}

      {tab === "map" && <ScopeMap targets={targets} onToggle={toggleTarget} />}

      <div className="flex flex-wrap items-center gap-x-8 gap-y-2.5 border-t border-border pt-4">
        <Checkbox checked={form.enforcePolicy || excludedActions.length > 0} disabled={!allHavePolicy || excludedActions.length > 0} onChange={form.setEnforcePolicy}>{t("교전 규칙을 실행 중에 강제")}</Checkbox>
        <Checkbox checked={form.reset} onChange={form.setReset}>{t("실행 전에 대상 환경 초기화")}</Checkbox>
      </div>
    </div>
  );
}
