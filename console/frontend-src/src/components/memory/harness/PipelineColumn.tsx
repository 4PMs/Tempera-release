import { ArrowDown, ArrowUp, FileText, Filter, MessageSquareText, Plus, Search, Trash2, type LucideIcon } from "@/components/ui/icons";
import type { HarnessComponent, HarnessComponentType } from "@/api/client";
import { cn } from "@/lib/utils";
import { Switch } from "@/components/ui/kit";
import { canMove, isRequired, summarize } from "./model.ts";

const ICON: Record<HarnessComponentType, LucideIcon> = { retrieval: Search, filter: Filter, format: FileText, instruction: MessageSquareText };

function Terminal({ children }: { children: string }) {
  return <div className="max-w-full truncate px-1 text-xs text-muted-foreground" title={children}>{children}</div>;
}

const Link = () => <div className="h-2" aria-hidden />;


/** The line between two steps with a + on it: the step the + adds goes in that place. */
function InsertLink({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <div className="pt-2">
      <button type="button" onClick={onClick} title={label} aria-label={label} className="flex h-8 w-full items-center gap-2 rounded-md border border-dashed border-border bg-transparent px-3 text-xs text-muted-foreground shadow-none outline-none transition-colors hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">
        <Plus className="size-4" aria-hidden />
        {label}
      </button>
    </div>
  );
}

function IconButton({ label, disabled, onClick, children }: { label: string; disabled?: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" title={label} aria-label={label} disabled={disabled} onClick={(event) => { event.stopPropagation(); onClick(); }} className="flex size-8 items-center justify-center rounded-md border-0 bg-transparent p-0 shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default disabled:opacity-30 disabled:hover:bg-transparent">
      {children}
    </button>
  );
}

/**
 * The harness as a column of steps, as Dify draws a workflow: the query goes in at the top, each component hands its result to the next, and
 * the prompt for the Run comes out at the bottom. Filters and instruction blocks are added and removed in place; retrieval and format stay.
 */
export function PipelineColumn({ components, selectedId, invalid, results, query, promptWords, onSelect, onToggle, onMove, onRemove, onAdd }: {
  components: HarnessComponent[];
  selectedId: string | null;
  invalid: Set<string>;
  /** what each step did on the last preview, by component id */
  results: Map<string, string>;
  query: string;
  /** words in the prompt the preview produced; null while there is no preview */
  promptWords: number | null;
  onSelect: (id: string) => void;
  onToggle: (id: string, enabled: boolean) => void;
  onMove: (id: string, direction: -1 | 1) => void;
  onRemove: (id: string) => void;
  onAdd: (type: "filter" | "instruction") => void;
}) {
  const lastFilter = components.map((component) => component.type).lastIndexOf("filter");
  const afterRetrieval = lastFilter >= 0 ? lastFilter : components.findIndex((component) => component.type === "retrieval");
  const lastIndex = components.length - 1;

  return (
    <div className="flex flex-col" aria-label="하네스 구성 요소">
      <p className="m-0 mb-3 text-xs text-muted-foreground">실행 순서 · {components.length}개</p>
      <Terminal>{query ? `질의 · ${query}` : "질의"}</Terminal>
      {components.map((component, index) => {
        const Icon = ICON[component.type];
        const selected = component.id === selectedId;
        const required = isRequired(component);
        return (
          <div key={component.id} className="flex flex-col">
            <Link />
            <div
              role="button" tabIndex={0} aria-pressed={selected} onClick={() => onSelect(component.id)}
              onKeyDown={(event) => { if (event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); onSelect(component.id); } }}
              className={cn("group flex cursor-pointer flex-col gap-1 rounded-lg border p-3 outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring", selected ? "border-foreground/30 bg-muted" : "border-border bg-card hover:bg-muted/60", !component.enabled && "opacity-60")}
            >
              <div className="flex items-start gap-2">
              <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center text-muted-foreground"><Icon className="size-4" aria-hidden /></span>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="truncate text-sm font-medium">{component.name}</span>
                  {invalid.has(component.id) && <span className="flex shrink-0 items-center gap-1 text-xs text-warning"><span className="size-1.5 rounded-full bg-warning-solid" aria-hidden />수정 필요</span>}
                </div>
                <p className="m-0 mt-1 truncate text-xs text-muted-foreground">{summarize(component)}</p>
                {results.has(component.id) && <p className="m-0 mt-1 truncate text-xs tabular-nums">→ {results.get(component.id)}</p>}
              </div>
              {!required && <span onClick={(event) => event.stopPropagation()}><Switch selected={component.enabled} appearance="toggle" onClick={() => onToggle(component.id, !component.enabled)}><span className="sr-only">{component.name} {component.enabled ? "끄기" : "켜기"}</span></Switch></span>}
              </div>
              <div className={cn("ml-auto flex w-full items-center justify-end", !selected && "hidden group-focus-within:flex")}>
                <IconButton label={`${component.name} 위로`} disabled={!canMove(components, component.id, -1)} onClick={() => onMove(component.id, -1)}><ArrowUp className="size-4" /></IconButton>
                <IconButton label={`${component.name} 아래로`} disabled={!canMove(components, component.id, 1)} onClick={() => onMove(component.id, 1)}><ArrowDown className="size-4" /></IconButton>
                {!required && <IconButton label={`${component.name} 삭제`} onClick={() => onRemove(component.id)}><Trash2 className="size-4" /></IconButton>}
              </div>
            </div>
            {index === afterRetrieval && <InsertLink label="필터 추가" onClick={() => onAdd("filter")} />}
            {index === lastIndex && <InsertLink label="지시문 추가" onClick={() => onAdd("instruction")} />}
          </div>
        );
      })}
      <Link />
      <Terminal>{promptWords == null ? "Run 프롬프트" : promptWords === 0 ? "Run 프롬프트 · 주입 없음" : `Run 프롬프트 · ${promptWords.toLocaleString("ko-KR")}단어`}</Terminal>
    </div>
  );
}
