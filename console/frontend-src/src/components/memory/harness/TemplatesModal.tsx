import { useRef, useState } from "react";
import type { HarnessComponent } from "@/api/client";
import { Button, Message, Modal, TabBar } from "@/components/ui/kit";
import { BUILTIN_TEMPLATES, TYPE_LABEL, applyVerb, isWhole, type Template } from "./model.ts";

type Tab = "builtin" | "mine";

function Chips({ components }: { components: HarnessComponent[] }) {
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
      {components.map((component, index) => (
        <span key={component.id} className="flex items-center gap-1">
          {index > 0 && <span aria-hidden>→</span>}
          <span className="rounded-md bg-muted px-2 py-0.5">{component.name === TYPE_LABEL[component.type] ? component.name : `${TYPE_LABEL[component.type]}: ${component.name}`}</span>
        </span>
      ))}
    </div>
  );
}

function Row({ template, onApply, onDelete }: { template: Template; onApply: () => void; onDelete?: () => void }) {
  const verb = applyVerb(template);
  return (
    <li className="flex items-center gap-4 rounded-lg border border-border bg-card p-3">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium">{template.name}</span>
        </div>
        {template.blurb && <div className="text-sm text-muted-foreground">{template.blurb}</div>}
        <Chips components={template.components} />
      </div>
      {onDelete && <Button appearance="subtle" label="삭제" onClick={onDelete} />}
      <Button appearance="secondary" label={verb} onClick={onApply} />
    </li>
  );
}

function Group({ title, templates, onApply, onDelete }: { title: string; templates: Template[]; onApply: (template: Template) => void; onDelete?: (template: Template) => void }) {
  if (templates.length === 0) return null;
  return (
    <section className="flex flex-col gap-2">
      <h3 className="m-0 text-xs font-medium text-muted-foreground">{title}</h3>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {templates.map((template) => <Row key={template.id} template={template} onApply={() => onApply(template)} onDelete={onDelete ? () => onDelete(template) : undefined} />)}
      </ul>
    </section>
  );
}

/**
 * Templates to put on the harness being edited. A whole one replaces the draft; a piece (a filter, an instruction block, a format) is added to
 * it, so a harness can be started from one and then given the pieces it needs. The reader's own, saved from a draft, are under their own tab.
 */
export function TemplatesModal({ open, mine, onClose, onApply, onDelete }: { open: boolean; mine: Template[]; onClose: () => void; onApply: (template: Template) => void; onDelete: (template: Template) => void }) {
  const returnFocus = useRef<null>(null);
  const [tab, setTab] = useState<Tab>("builtin");
  const apply = (template: Template) => { onApply(template); onClose(); };
  const split = (templates: Template[]) => ({ whole: templates.filter((t) => isWhole(t.components)), pieces: templates.filter((t) => !isWhole(t.components)) });
  const builtin = split(BUILTIN_TEMPLATES);
  const own = split(mine);
  return (
    <Modal open={open} returnFocus={returnFocus} onRequestClose={onClose} style={{ width: 680 }}>
      <Modal.Header title="템플릿" onRequestClose={onClose} />
      <Modal.Body>
        <div className="flex flex-col gap-4">
          <TabBar activeTabId={tab} onChange={(_event: unknown, change: { selectedTabId?: string }) => setTab(String(change.selectedTabId) as Tab)}>
            <TabBar.Tab tabId="builtin" label={`기본 ${BUILTIN_TEMPLATES.length}`} />
            <TabBar.Tab tabId="mine" label={`내 템플릿 ${mine.length}`} />
          </TabBar>
          {tab === "builtin" && (
            <>
              <Group title="통째로 불러오기 · 지금 구성을 바꿉니다" templates={builtin.whole} onApply={apply} />
              <Group title="지금 구성에 붙이기" templates={builtin.pieces} onApply={apply} />
            </>
          )}
          {tab === "mine" && (mine.length === 0
            ? <Message type="info">저장한 템플릿이 없습니다. 하네스를 만든 뒤 “템플릿으로 저장”을 누르면 여기에 쌓입니다</Message>
            : (
              <>
                <Group title="통째로 불러오기 · 지금 구성을 바꿉니다" templates={own.whole} onApply={apply} onDelete={onDelete} />
                <Group title="지금 구성에 붙이기" templates={own.pieces} onApply={apply} onDelete={onDelete} />
              </>
            ))}
        </div>
      </Modal.Body>
    </Modal>
  );
}
