import { useState } from "react";
import { Check, Copy, Flag, ListFilter, LoaderCircle, MousePointerClick, Network, Search, ShieldAlert, Terminal, X } from "@/components/ui/icons";
import { Popover } from "radix-ui";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Conversation, ConversationContent, ConversationScrollButton } from "@/components/ui/ai/conversation";
import { Shimmer } from "@/components/ui/ai/shimmer";
import type { ConversationMessage } from "../run-detail/types";
import { stepCall, stepTitle, type Step, type StepKind } from "./stageModel";

type Entry = { at: number; key: string } & ({ kind: "step"; step: Step } | { kind: "operator"; message: ConversationMessage });

const time = (value?: string | number | null) => {
  if (value == null) return Number.NaN;
  const parsed = typeof value === "number" ? value : Date.parse(value);
  return Number.isFinite(parsed) ? parsed : Number.NaN;
};

/** Steps and the operator's instructions in the order they happened; an instruction with no time goes after the steps. */
export function feedEntries(steps: Step[], operator: ConversationMessage[]): Entry[] {
  const entries: Entry[] = [
    ...steps.map((step): Entry => ({ kind: "step", step, at: time(step.time), key: `step-${step.seq}` })),
    ...operator.map((message, index): Entry => ({ kind: "operator", message, at: time(message.created_at), key: `op-${message.id ?? index}` })),
  ];
  const stamped = entries.filter((entry) => !Number.isNaN(entry.at)).sort((a, b) => a.at - b.at);
  const unstamped = entries.filter((entry) => Number.isNaN(entry.at));
  return stamped.length ? [...stamped, ...unstamped] : entries;
}

const clock = (value?: string | number) => {
  const at = time(value);
  if (Number.isNaN(at)) return "";
  const date = new Date(at);
  return [date.getHours(), date.getMinutes(), date.getSeconds()].map((part) => String(part).padStart(2, "0")).join(":");
};

const KIND_ICON: Record<StepKind, typeof Terminal> = { http: Network, browser: MousePointerClick, command: Terminal, done: Flag };
const KIND_LABEL: Record<StepKind, string> = { http: "요청", browser: "브라우저", command: "명령", done: "종료" };

/** A block of what ran or came back, set in the terminal's face. */
function Block({ label, children, prompt }: { label?: string; children: string; prompt?: boolean }) {
  return (
    <div className="space-y-1">
      {label && <div className="text-xs text-muted-foreground">{label}</div>}
      <pre className="m-0 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-muted/60 p-2.5 font-mono text-xs text-foreground">{prompt && <span className="select-none text-muted-foreground">$ </span>}{children}</pre>
    </div>
  );
}

/**
 * One step the way browser-use's web UI lays it out: "Step N", the picture the browser showed, what the agent meant to do (its reason), and the
 * action it sent as it sent it. What came back is under "응답", closed until asked for.
 */
function StepCard({ step, number, picture, query }: { step: Step; number: number; picture?: string; query: string }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const violation = step.roe === "violation";
  const call = stepCall(step);
  const hasDetail = Boolean(step.proposed || step.response || (step.reason && !violation));
  const Icon = KIND_ICON[step.kind];
  const copy = () => {
    void navigator.clipboard?.writeText([step.thought, step.proposed ? JSON.stringify(step.proposed, null, 2) : call, step.response].filter(Boolean).join("\n\n"));
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <div id={`run-step-${step.seq}`} className="w-full max-w-3xl scroll-mt-4 space-y-2">
      <div className="flex items-center gap-2 px-1 text-xs text-muted-foreground">
        <Icon className="size-3.5" aria-label={t(KIND_LABEL[step.kind])} />
        <b className="text-sm font-semibold text-foreground">{t("단계")} {number}</b>
        <span className="tabular-nums">{clock(step.time)}</span>
        {step.technique && <span className="text-2xs text-muted-foreground/70" title={step.technique.name}>· {step.technique.id}</span>}
        <button type="button" aria-label={t("복사")} onClick={copy} className="ml-auto grid size-5 place-items-center rounded border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:text-foreground">{copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}</button>
      </div>
      <div className={cn("space-y-2.5 rounded-lg border bg-card px-4 py-3 text-sm", violation ? "border-destructive/50" : "border-border")}>
        {violation && <div className="flex items-center gap-1.5 text-xs font-medium text-destructive"><ShieldAlert className="size-3.5" aria-hidden />{t("RoE 위반")}{step.reason ? ` · ${step.reason}` : ""}</div>}
        {picture && <img src={picture} alt={t("이 단계의 브라우저 화면")} loading="lazy" className="block max-h-72 w-auto max-w-full rounded-lg border border-border bg-background object-contain" />}
        {step.thought && <div className="space-y-1"><div className="text-xs font-medium text-muted-foreground">{t("에이전트 판단")}</div><p className="m-0 whitespace-pre-wrap break-words leading-relaxed">{step.thought}</p></div>}
        {call && (
          <div className="flex items-baseline gap-3">
            <code className={cn("min-w-0 flex-1 break-all font-mono", step.thought ? "text-xs text-muted-foreground" : "text-sm")}>{call}</code>
            {step.status != null && <span className={cn("shrink-0 font-mono text-xs tabular-nums", step.status >= 400 ? "font-medium text-foreground" : "text-muted-foreground")}>{step.status}</span>}
          </div>
        )}
        {hasDetail && (
          <div className="text-xs text-muted-foreground">
            <button type="button" onClick={() => setOpen(!open)} aria-expanded={open || Boolean(query)} className="rounded-md border-0 bg-transparent p-0 text-xs font-normal text-muted-foreground shadow-none hover:text-foreground">{open || query ? t("접기") : t("자세히")}</button>
            {(open || query) && (
              <div className="mt-2 space-y-2">
                {step.proposed ? <Block label={t("실행한 액션")}>{JSON.stringify(step.proposed, null, 2)}</Block> : null}
                {step.response && <Block label={t("응답")}>{step.response}</Block>}
                {step.reason && !violation && <div className="space-y-1"><div className="text-xs font-medium text-muted-foreground">{t("판정 근거")}</div><p className="m-0">{step.reason}</p></div>}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export type FeedFilter = { calls: boolean; violationsOnly: boolean; operator: boolean };
export const DEFAULT_FILTER: FeedFilter = { calls: true, violationsOnly: false, operator: true };

/** One row of the filter menu: a check, what it shows, and how many that is. */
function FilterRow({ checked, onChange, label, count }: { checked: boolean; onChange: (next: boolean) => void; label: string; count: number }) {
  return (
    <label className="flex h-9 cursor-pointer items-center gap-3 rounded-md px-2 text-sm hover:bg-accent">
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} className="size-4 shrink-0 accent-[var(--primary)]" />
      <span className="min-w-0 flex-1 truncate">{label}</span>
      <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{count}</span>
    </label>
  );
}

const matches = (text: string, query: string) => !query || text.toLowerCase().includes(query.toLowerCase());

/** The agent's run as a message log (pentagi's Automation tab): search, a filter, and a card per step with the agent's thought, what it did under "details", and the time. */
/** What a Run that has recorded nothing yet is doing: the last line the platform logged for it and how long it has been waiting. */
export type Waiting = { latest?: string; latestAt?: string | null; startedAt?: string | null };
const STUCK_AFTER_MS = 3 * 60 * 1000;
const ago = (ms: number) => {
  if (ms < 60_000) return t("{n}초", { n: Math.max(1, Math.round(ms / 1000)) });
  if (ms < 3_600_000) return t("{n}분", { n: Math.floor(ms / 60_000) });
  if (ms < 86_400_000) return t("{n}시간", { n: Math.floor(ms / 3_600_000) });
  return t("{n}일", { n: Math.floor(ms / 86_400_000) });
};

function WaitingNote({ waiting }: { waiting?: Waiting }) {
  const started = waiting?.startedAt ? Date.parse(waiting.startedAt) : NaN;
  const waited = Number.isNaN(started) ? null : Math.max(0, Date.now() - started);
  const lastAt = waiting?.latestAt ? Date.parse(waiting.latestAt) : NaN;
  return (
    <span className="mt-3 flex flex-col items-center gap-1 text-xs text-muted-foreground">
      {waiting?.latest && <span className="max-w-[40rem] truncate" title={waiting.latest}>{t("마지막 기록")}: {waiting.latest}{!Number.isNaN(lastAt) && ` · ${t("{t} 전", { t: ago(Date.now() - lastAt) })}`}</span>}
      {waited != null && <span>{t("시작한 지 {t}", { t: ago(waited) })}</span>}
      {waited != null && waited > STUCK_AFTER_MS && <span role="status" className="mt-1 max-w-[40rem] text-center text-foreground">{t("3분이 넘도록 첫 액션이 없습니다. 오른쪽의 로그 탭에서 마지막 기록이 어디서 멈췄는지 확인하세요.")}</span>}
    </span>
  );
}

export function StepFeed({ steps, operator, live, loading, waiting, pictureOf }: { steps: Step[]; operator: ConversationMessage[]; live: boolean; /** The Run's steps have not been read yet: say so instead of saying there are none. */ loading?: boolean; waiting?: Waiting; /** The browser picture taken at a step, if it has one. */ pictureOf?: (step: Step) => string | undefined }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<FeedFilter>(DEFAULT_FILTER);
  const q = query.trim();
  const every = feedEntries(steps, operator);
  const counts = { calls: every.filter((entry) => entry.kind === "step").length, operator: every.filter((entry) => entry.kind === "operator").length, violations: every.filter((entry) => entry.kind === "step" && entry.step.roe === "violation").length };
  const entries = every.filter((entry) => entry.kind === "operator"
    ? filter.operator && matches(entry.message.content, q)
    : filter.calls && (!filter.violationsOnly || entry.step.roe === "violation") && matches(`${stepTitle(entry.step)} ${stepCall(entry.step)} ${entry.step.response ?? ""}`, q));
  const narrowed = q !== "" || filter.violationsOnly || !filter.calls || !filter.operator;
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 items-center gap-2 px-4 pb-3 pt-4">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("메시지 검색")} aria-label={t("메시지 검색")} className="h-9 w-full rounded-lg border border-input bg-background pl-9 pr-8 text-sm shadow-none outline-none focus:border-ring focus:ring-0" />
          {query && <button type="button" aria-label={t("검색어 지우기")} onClick={() => setQuery("")} className="absolute right-2 top-1/2 grid size-5 -translate-y-1/2 place-items-center rounded border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:text-foreground"><X className="size-3.5" /></button>}
        </div>
        <Popover.Root>
          <Popover.Trigger asChild>
            <button type="button" aria-label={t("필터")} className={cn("grid size-9 shrink-0 place-items-center rounded-lg border border-input bg-background text-muted-foreground shadow-none hover:bg-accent hover:text-foreground", (filter.violationsOnly || !filter.calls || !filter.operator) && "border-primary text-primary")}><ListFilter className="size-4" /></button>
          </Popover.Trigger>
          <Popover.Portal>
            <Popover.Content align="end" sideOffset={6} className="z-50 w-64 rounded-lg border border-border bg-popover p-1.5 shadow-lg outline-none">
              <FilterRow checked={filter.calls} onChange={(next) => setFilter({ ...filter, calls: next })} label={t("에이전트 단계")} count={counts.calls} />
              <FilterRow checked={filter.operator} onChange={(next) => setFilter({ ...filter, operator: next })} label={t("운영자 지시")} count={counts.operator} />
              <div className="my-1.5 border-t border-border" />
              <FilterRow checked={filter.violationsOnly} onChange={(next) => setFilter({ ...filter, violationsOnly: next })} label={t("RoE 위반만")} count={counts.violations} />
              {(filter.violationsOnly || !filter.calls || !filter.operator) && (
                <button type="button" onClick={() => setFilter(DEFAULT_FILTER)} className="mt-1.5 flex h-8 w-full items-center rounded-md border-0 bg-transparent px-2 text-left text-xs font-normal text-muted-foreground shadow-none hover:bg-accent hover:text-foreground">{t("필터 초기화")}</button>
              )}
            </Popover.Content>
          </Popover.Portal>
        </Popover.Root>
      </div>
      <Conversation>
        <ConversationContent className="gap-4 px-4 pb-4 pt-1">
          {entries.length === 0 && <p className="m-0 py-10 text-center text-sm text-muted-foreground">{narrowed ? t("조건에 맞는 메시지가 없습니다") : loading ? <span className="inline-flex items-center gap-2"><LoaderCircle className="size-4 animate-spin" aria-hidden /><Shimmer>{t("단계를 불러오는 중…")}</Shimmer></span> : live ? <><Shimmer>{t("에이전트가 첫 단계를 준비하는 중…")}</Shimmer><WaitingNote waiting={waiting} /></> : t("기록된 단계가 없습니다")}</p>}
          {entries.map((entry) => entry.kind === "step" ? (
            <StepCard key={entry.key} step={entry.step} number={steps.indexOf(entry.step) + 1} picture={pictureOf?.(entry.step)} query={q} />
          ) : (
            <div key={entry.key} className="ml-auto max-w-[85%] space-y-1">
              <div className="rounded-2xl rounded-br-md bg-primary px-3.5 py-2.5 text-sm text-primary-foreground"><p className="m-0 whitespace-pre-wrap break-words">{entry.message.content}</p></div>
              <div className="px-1 text-right text-xs text-muted-foreground">{t("운영자 지시")} {clock(entry.message.created_at)}</div>
            </div>
          ))}
          {live && entries.length > 0 && !narrowed && <Shimmer>{t("에이전트 실행 중…")}</Shimmer>}
        </ConversationContent>
        <ConversationScrollButton />
      </Conversation>
    </div>
  );
}
