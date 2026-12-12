import { Clock3, Loader2, SendHorizontal, UserRound } from "@/components/ui/icons";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { api } from "../../api/client";
import { isTerminalStatus } from "../run-history/types";
import type { ScenarioBriefingData } from "../ScenarioBriefing";
import type { ConversationMessage, RunDetailResponse } from "./types";
import { formatRelativeTime } from "../../utils/format";
import { Hint } from "@/components/ui/hint";
import { useRunPulse } from "../live/runPulse";

/** How many 500ms beats of the shared Run pulse make up this panel's own refresh cadence. */
const PULSE_BEATS = 3; // ~1500ms

type AddedPrompt = { prompt_id: string; content: string; created_at?: string };

const toPrompts = (items: Record<string, unknown>[] | undefined): AddedPrompt[] =>
  (items ?? [])
    .filter((item) => typeof item.content === "string" && item.content.trim())
    .map((item) => ({ prompt_id: String(item.prompt_id ?? item.created_at ?? item.content), content: String(item.content), created_at: typeof item.created_at === "string" ? item.created_at : undefined }));

export type LiveRun = {
  running: boolean;
  loading: boolean;
  briefing?: ScenarioBriefingData | null;
  sent: AddedPrompt[];
  conversation: ConversationMessage[];
  sending: boolean;
  error: string;
  send: (content: string) => Promise<{ ok: boolean; resumed: boolean }>;
};

export function useLiveRun(runId: string, status: string): LiveRun {
  const running = !isTerminalStatus(status) && status !== "stopping";
  const [loading, setLoading] = useState(true);
  const [briefing, setBriefing] = useState<ScenarioBriefingData | null>();
  const [sent, setSent] = useState<AddedPrompt[]>([]);
  const [conversation, setConversation] = useState<ConversationMessage[]>([]);
  // What was just typed, shown the instant it's submitted instead of only once the server round-trip (addRunPrompt,
  // then a full re-fetch) completes — a composer that sits on the sent text for a visible beat feels stuck. Dropped
  // once the real conversation (from any refresh, this send's own or a background poll) contains the same content.
  const [optimistic, setOptimistic] = useState<ConversationMessage[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  // The composer's own request can time out client-side while the server keeps working past it (a slow Gateway
  // session or a backlog of stale Runs to settle): the instruction still lands a few seconds later. Once the next
  // poll shows it arrived, the stale "failed" banner is wrong and confusing — clear it instead of leaving it stuck
  // beside a transcript that is visibly progressing.
  const landedCount = useRef(0);

  const refresh = useCallback(
    () => api.getDetail(runId).then((detail: RunDetailResponse & { summary?: { briefing?: ScenarioBriefingData | null } }) => {
      const nextSent = toPrompts(detail.added_prompts);
      const nextConversation = detail.conversation ?? [];
      setBriefing(detail.summary?.briefing ?? null);
      setSent(nextSent);
      setConversation(nextConversation);
      // The real conversation has caught up with the optimistic echo once it carries the same text; keep the rest
      // (a second message typed before the first one confirmed) showing until they, too, land.
      setOptimistic((current) => current.filter((msg) => !nextConversation.some((real) => real.source === "console" && real.content === msg.content)));
      if (nextSent.length > landedCount.current) setError("");
      landedCount.current = nextSent.length;
    }).catch(() => undefined),
    [runId],
  );

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setBriefing(undefined);
    setSent([]);
    setConversation([]);
    setError("");
    landedCount.current = 0;
    void refresh().finally(() => !cancelled && setLoading(false));
    return () => { cancelled = true; };
  }, [refresh]);

  // Shares the Run page's single beat with every other panel instead of its own offset timer; the mount effect
  // above already covers the first load, so only the later beats trigger a refresh here.
  const pulse = useRunPulse(runId, running);
  useEffect(() => { if (running && pulse > 0 && pulse % PULSE_BEATS === 0) void refresh(); }, [pulse, running, refresh]);

  const send = async (content: string) => {
    const text = content.trim();
    if (!text || sending) return { ok: false, resumed: false };
    const echoId = `optimistic-${Date.now()}`;
    setOptimistic((current) => [...current, { id: echoId, content: text, source: "console", created_at: new Date().toISOString() }]);
    setSending(true);
    setError("");
    try {
      const reply = await api.addRunPrompt(runId, text);
      // The server answers 200 for an instruction it refused; that is not "sent", and the draft must stay.
      if (reply?.status === "rejected") throw new Error(reply.reason ? `${reply.reason}` : "The instruction was rejected.");
      await refresh();
      return { ok: true, resumed: Boolean((reply as { resumed?: boolean } | undefined)?.resumed) };
    } catch (reason) {
      setOptimistic((current) => current.filter((msg) => msg.id !== echoId));
      setError(reason instanceof Error ? reason.message : "Could not send the message.");
      return { ok: false, resumed: false };
    } finally {
      setSending(false);
    }
  };
  const shownConversation = useMemo(() => [...conversation, ...optimistic], [conversation, optimistic]);
  return { running, loading, briefing, sent, conversation: shownConversation, sending, error, send };
}

export function ConversationTimeline({ messages }: { messages: ConversationMessage[] }) {
  if (messages.length === 0) return null;
  return (
    <section aria-label="Conversation" className="rounded-lg border border-border bg-card shadow-sm">
      <div className="flex items-center justify-between border-b border-border px-4 py-3">
        <div>
          <h2 className="m-0 text-sm font-semibold">Conversation</h2>
          <p className="m-0 mt-0.5 text-xs text-muted-foreground">User context received during this run</p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-primary/10 px-2 py-1 text-xs font-medium text-primary">
          <span className="size-1.5 rounded-full bg-primary" />{messages.length} messages
        </span>
      </div>
      <ol className="m-0 flex list-none flex-col gap-3 p-4">
        {messages.map((message, index) => (
          <li key={`${message.id ?? message.created_at ?? "message"}-${index}`} className="flex items-start gap-3">
            <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-full border border-border bg-secondary text-muted-foreground" aria-hidden="true">
              <UserRound className="size-3.5" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="mb-1 flex items-center gap-2">
                <span className="text-xs font-medium">{message.source === "console" ? "Operator" : "Scenario user"}</span>
                {message.phase && <span className="rounded-full bg-secondary px-1.5 py-0.5 text-2xs font-medium text-muted-foreground">{message.phase}</span>}
                {message.step != null && <span className="ml-auto text-2xs text-muted-foreground">Step {message.step}</span>}
              </div>
              <div className="rounded-lg rounded-tl-sm border border-border bg-secondary/45 px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap break-words">
                {message.content}
              </div>
              {message.created_at && <div className="mt-1 flex items-center gap-1 text-2xs text-muted-foreground"><Clock3 className="size-3" />{formatRelativeTime(message.created_at)}</div>}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function SentPrompts({ sent }: { sent: AddedPrompt[] }) {
  return <ConversationTimeline messages={sent.map((prompt) => ({ id: prompt.prompt_id, content: prompt.content, source: "console", created_at: prompt.created_at }))} />;
}

const MAX_INPUT_HEIGHT = 128;

function PromptComposer({ live }: { live: LiveRun }) {
  const [draft, setDraft] = useState("");
  const field = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const node = field.current;
    if (!node) return;
    node.style.height = "auto";
    node.style.height = `${Math.min(node.scrollHeight, MAX_INPUT_HEIGHT)}px`;
  }, [draft]);
  const submit = async () => {
    const text = draft;
    setDraft(""); // cleared on submit, not on reply — the optimistic echo is what shows it was sent
    if (!(await live.send(text)).ok) setDraft(text); // rejected or failed: give the text back instead of losing it
  };
  const empty = !draft.trim();
  return (
    <div className="shrink-0 border-t border-border bg-background px-5 py-3">
      <div className="flex items-end gap-2 rounded-lg border border-border bg-card py-1.5 pl-3 pr-1.5 shadow-sm transition-shadow focus-within:ring-2 focus-within:ring-ring">
        <textarea
          ref={field}
          rows={1}
          value={draft}
          disabled={live.sending}
          aria-label="Send a message to the agent"
          placeholder="Add context, clarify the request, or correct the agent…"
          title="Ctrl+Enter to send"
          className="max-h-32 min-h-8 flex-1 resize-none border-0 bg-transparent py-1.5 text-sm leading-snug shadow-none outline-none placeholder:text-muted-foreground disabled:opacity-60"
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
              event.preventDefault();
              void submit();
            }
          }}
        />
        <Hint label={"Send"}><button type="button" aria-label="Send" disabled={empty || live.sending} onClick={() => void submit()} className={cn("grid size-8 shrink-0 place-items-center rounded-lg border-0 p-0 shadow-none transition-colors [&_svg]:size-4", empty || live.sending ? "bg-secondary text-muted-foreground" : "bg-primary text-primary-foreground hover:bg-primary/90")}>
          {live.sending ? <Loader2 className="animate-spin" /> : <SendHorizontal />}
        </button></Hint>
      </div>
      {live.error && <p role="alert" className="m-0 mt-1.5 text-xs text-destructive">{live.error}</p>}
    </div>
  );
}

export function LiveRunPanel({ runId, status, header, children }: { runId: string; status: string; header?: ReactNode; children: (live: LiveRun) => ReactNode }) {
  const live = useLiveRun(runId, status);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        <div className="flex flex-col gap-4">
          {header}
          {children(live)}
        </div>
      </div>
      {live.running && <PromptComposer live={live} />}
    </div>
  );
}
