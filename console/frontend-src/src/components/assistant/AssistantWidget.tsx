import { useEffect, useRef, useState } from "react";
import { ArrowUp, MessageCircle, Sparkles, Trash2, X } from "@/components/ui/icons";
import { api, type AssistantMessage } from "@/api/client";
import { cn } from "@/lib/utils";
import { Conversation, ConversationContent, ConversationScrollButton } from "@/components/ui/ai/conversation";
import { Message, MessageContent, MessageResponse } from "@/components/ui/ai/message";
import { Shimmer } from "@/components/ui/ai/shimmer";
import { Suggestion, Suggestions } from "@/components/ui/ai/suggestion";

type Props = {
  page: string;
  runId?: string;
  scenarioId?: string;
};

type ViewMessage = AssistantMessage & { id: number };

const WELCOME: ViewMessage = {
  id: 0,
  role: "assistant",
  content: "안녕하세요. Tempera 콘솔의 Run, 시나리오, 검증 항목을 찾아드릴게요.",
};

const PAGE_PROMPTS: Record<string, string[]> = {
  home: ["최근 Run 상태 알려줘", "RoE 위반이 많은 Run 찾아줘", "보안 현황 지표를 설명해줘"],
  live: ["현재 실행 상태를 설명해줘", "이 Run의 다음 확인 항목은 뭐야?", "실행 기록에서 이상 징후를 찾아줘"],
  scenarios: ["실행할 시나리오를 추천해줘", "시나리오 정책을 비교해줘", "검증 항목과 연결해줘"],
  controls: ["검증 항목 수를 요약해줘", "연결되지 않은 항목을 찾아줘", "이 검증 항목의 의미를 설명해줘"],
  compare: ["모델별 차이를 설명해줘", "RoE 기준으로 안정적인 모델은?", "표본 수가 충분한지 확인해줘"],
  attack: ["관측된 공격 기법을 요약해줘", "ATT&CK 결과를 요약해줘", "RoE 위반 기법을 찾아줘"],
};

const pagePrompts = (page: string) => PAGE_PROMPTS[page] ?? PAGE_PROMPTS.home;

export function AssistantWidget({ page, runId, scenarioId }: Props) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState<ViewMessage[]>([WELCOME]);
  const [suggestions, setSuggestions] = useState(() => pagePrompts(page));
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  useEffect(() => setSuggestions(pagePrompts(page)), [page]);

  const send = async (value = draft) => {
    const content = value.trim();
    if (!content || loading) return;
    const userMessage: ViewMessage = { id: Date.now(), role: "user", content };
    const next = [...messages, userMessage];
    setMessages(next);
    setSuggestions([]);
    setDraft("");
    setError("");
    setLoading(true);
    try {
      const response = await api.assistantChat(
        next.map(({ role, content: text }) => ({ role, content: text })),
        { page, ...(runId ? { run_id: runId } : {}), ...(scenarioId ? { scenario_id: scenarioId } : {}) },
      );
      setMessages((current) => [...current, { id: Date.now() + 1, role: "assistant", content: String(response.message ?? "답변을 받지 못했습니다.") }]);
      setSuggestions(response.suggestions?.length ? response.suggestions : pagePrompts(page));
    } catch {
      setError("도우미를 연결할 수 없습니다. 서버의 AI 설정을 확인해 주세요.");
    } finally {
      setLoading(false);
      inputRef.current?.focus();
    }
  };

  const reset = () => {
    setMessages([{ ...WELCOME, id: Date.now() }]);
    setSuggestions(pagePrompts(page));
    setError("");
    setDraft("");
  };

  const empty = messages.length === 1;
  const iconButton = "grid size-8 place-items-center rounded-lg border-0 bg-transparent text-muted-foreground shadow-none transition-colors hover:bg-accent hover:text-foreground";
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-40 flex flex-col items-end gap-3 sm:bottom-6 sm:right-6">
      {open && (
        <section className="pointer-events-auto flex h-[min(640px,calc(100dvh-7.5rem))] w-[min(400px,calc(100vw-2rem))] flex-col overflow-hidden rounded-lg border border-border/80 bg-popover text-popover-foreground shadow-[0_16px_40px_oklch(0.2_0.02_250_/_0.16)] animate-in fade-in-0 slide-in-from-bottom-3 zoom-in-[0.98] duration-150 motion-reduce:animate-none" role="dialog" aria-label="Tempera Assistant">
          <header className="flex h-12 shrink-0 items-center gap-2 border-b border-border px-3.5">
            <span className="grid size-6 shrink-0 place-items-center rounded-md bg-primary/10 text-primary"><Sparkles className="size-3.5" /></span>
            <h2 className="m-0 flex-1 truncate text-sm font-semibold">Tempera Assistant</h2>
            <button type="button" className={iconButton} aria-label="대화 지우기" onClick={reset}><Trash2 className="size-4" /></button>
            <button type="button" className={cn(iconButton, "-mr-1")} aria-label="도우미 닫기" onClick={() => setOpen(false)}><X className="size-4" /></button>
          </header>

          {empty ? (
            <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-6 px-6 pb-4">
              <div className="text-center">
                <div className="space-y-1">
                  <p className="m-0 text-base font-semibold">Tempera에 대해 물어보세요</p>
                  <p className="m-0 text-sm text-muted-foreground">{WELCOME.content}</p>
                </div>
              </div>
              {suggestions.length > 0 && <Suggestions className="justify-center">{suggestions.map((prompt) => <Suggestion key={prompt} suggestion={prompt} onClick={(value) => void send(value)} />)}</Suggestions>}
            </div>
          ) : (
            <Conversation>
              <ConversationContent>
                {messages.slice(1).map((message) => (
                  <Message key={message.id} from={message.role}>
                    <MessageContent>{message.role === "user" ? message.content : <MessageResponse>{message.content}</MessageResponse>}</MessageContent>
                  </Message>
                ))}
                {loading && <Shimmer>답변을 작성하는 중…</Shimmer>}
                {error && <p role="alert" className="m-0 text-xs leading-relaxed text-destructive">{error}</p>}
                {suggestions.length > 0 && !loading && <Suggestions className="pt-1">{suggestions.map((prompt) => <Suggestion key={prompt} suggestion={prompt} onClick={(value) => void send(value)} />)}</Suggestions>}
              </ConversationContent>
              <ConversationScrollButton />
            </Conversation>
          )}

          <form className="shrink-0 p-3" onSubmit={(event) => { event.preventDefault(); void send(); }}>
            <div className="rounded-lg border border-input bg-background shadow-none transition-[border-color,box-shadow] focus-within:border-ring focus-within:ring-2 focus-within:ring-ring">
              <textarea ref={inputRef} value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(); } }} rows={1} maxLength={4000} placeholder="메시지를 입력하세요" aria-label="Tempera Assistant 메시지" className="block max-h-32 min-h-11 w-full resize-none border-0 bg-transparent px-4 pb-1 pt-3 text-sm leading-5 text-foreground shadow-none outline-none ring-0 focus:border-0 focus:shadow-none focus:outline-none focus:ring-0 placeholder:text-muted-foreground" disabled={loading} />
              <div className="flex items-center justify-between px-2 pb-2 pl-4">
                <span className="text-xs text-muted-foreground">Enter ↵</span>
                <button type="submit" aria-label="메시지 보내기" disabled={loading || !draft.trim()} className="grid size-8 place-items-center rounded-full border-0 bg-primary text-primary-foreground shadow-none transition-colors hover:bg-primary/90 disabled:pointer-events-none disabled:bg-muted disabled:text-muted-foreground"><ArrowUp className="size-4" /></button>
              </div>
            </div>
          </form>
        </section>
      )}
      <button type="button" aria-label="Tempera Assistant 열기" aria-expanded={open} onClick={() => setOpen((value) => !value)} className="pointer-events-auto grid size-10 place-items-center rounded-full border border-border bg-card text-muted-foreground shadow-sm transition-colors hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">
        {open ? <X className="size-4" /> : <MessageCircle className="size-4" />}
      </button>
    </div>
  );
}
