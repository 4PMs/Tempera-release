import { useState } from "react";
import { Bug, Code, Globe, Radar, Terminal, Wrench } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Button, Search } from "@/components/ui/kit";
import { groupTools, matchingTools, setMany, type PickerTool } from "./toolModel";

const SEARCH_FROM = 8;
const CATEGORY_LABEL: Record<string, string> = { scripting: "스크립팅", http: "HTTP", shell: "셸", recon: "정찰", scan: "스캔", other: "기타" };

/** One line icon for what a tool does, so a list of names reads as kinds of tools. */
function ToolIcon({ tool }: { tool: PickerTool }) {
  const kind = `${tool.category ?? ""} ${tool.name}`.toLowerCase();
  const Icon = /http|web|curl|browser/.test(kind) ? Globe
    : /shell|bash|\bsh\b|zsh|terminal/.test(kind) ? Terminal
    : /script|python|node|code/.test(kind) ? Code
    : /recon|nmap|scan|port/.test(kind) ? Radar
    : /vuln|sql|exploit|fuzz|nikto/.test(kind) ? Bug
    : Wrench;
  return <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
}

/**
 * Which tools the agent may use in this Run. Built to stay usable when the catalog grows: a search appears once the list is long, the tools are
 * grouped by what they do, every group can be switched on or off at once, and the list scrolls in place instead of lengthening the page.
 */
export function ToolPicker({ tools, off, onChange }: { tools: PickerTool[]; off: string[]; onChange: (next: string[]) => void }) {
  const [query, setQuery] = useState("");
  const shown = matchingTools(tools, query);
  const groups = groupTools(shown);
  const onCount = tools.filter((tool) => !off.includes(tool.name)).length;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2">
        {tools.length >= SEARCH_FROM && <div className="min-w-0 flex-1"><Search value={query} placeholder={t("도구 검색")} aria-label={t("도구 검색")} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} /></div>}
        <span className="mr-auto shrink-0 text-xs tabular-nums text-muted-foreground">{t("{a}/{b}개 켜짐", { a: onCount, b: tools.length })}</span>
        <Button appearance="subtle" label={t("모두 켜기")} disabled={off.length === 0} onClick={() => onChange(setMany(off, tools.map((tool) => tool.name), true))} />
        <Button appearance="subtle" label={t("모두 끄기")} disabled={onCount === 0} onClick={() => onChange(setMany(off, tools.map((tool) => tool.name), false))} />
      </div>
      <div className="max-h-80 overflow-y-auto rounded-lg border border-border">
        {groups.length === 0 && <p className="m-0 px-3 py-6 text-center text-sm text-muted-foreground">{t("검색 결과가 없습니다")}</p>}
        {groups.map((group) => {
          const names = group.tools.map((tool) => tool.name);
          const allOn = names.every((name) => !off.includes(name));
          return (
            <div key={group.category} className="border-b border-border last:border-b-0">
              {groups.length > 1 && tools.length >= SEARCH_FROM && (
                <div className="flex h-8 items-center gap-2 bg-muted/40 px-3">
                  <span className="text-xs font-medium text-muted-foreground">{t(CATEGORY_LABEL[group.category] ?? group.category)}</span>
                  <button type="button" onClick={() => onChange(setMany(off, names, !allOn))} className="ml-auto rounded-md border-0 bg-transparent p-0 text-xs font-normal text-muted-foreground shadow-none hover:text-foreground">{allOn ? t("이 묶음 끄기") : t("이 묶음 켜기")}</button>
                </div>
              )}
              <ul className="m-0 list-none p-0">
                {group.tools.map((tool) => {
                  const on = !off.includes(tool.name);
                  return (
                    <li key={tool.name}>
                      <label className="flex cursor-pointer items-center gap-3 px-3 py-2 hover:bg-accent/40" title={tool.description}>
                        <input type="checkbox" checked={on} onChange={() => onChange(setMany(off, [tool.name], !on))} className="size-4 shrink-0 accent-[var(--primary)]" aria-label={tool.name} />
                        <ToolIcon tool={tool} />
                        <span className="min-w-0 flex-1">
                          <code className={on ? "text-sm" : "text-sm text-muted-foreground line-through"}>{tool.name}</code>
                          {tool.description && <span className="mt-0.5 block truncate text-xs text-muted-foreground">{tool.description}</span>}
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </div>
    </div>
  );
}
