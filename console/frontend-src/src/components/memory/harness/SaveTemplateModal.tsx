import { useEffect, useRef, useState } from "react";
import type { HarnessComponent } from "@/api/client";
import { Checkbox, Field } from "@/components/ui/field";
import { Button, Message, Modal, Text } from "@/components/ui/kit";
import { TYPE_LABEL, problems } from "./model.ts";

/**
 * Save part or all of the draft as a template. Tick the components that belong in it: all of them makes a whole harness to start from, one
 * filter makes a piece that can be added to any other harness later.
 */
export function SaveTemplateModal({ open, components, onClose, onSave }: { open: boolean; components: HarnessComponent[]; onClose: () => void; onSave: (name: string, blurb: string, chosen: HarnessComponent[]) => Promise<void> }) {
  const returnFocus = useRef<null>(null);
  const [name, setName] = useState("");
  const [blurb, setBlurb] = useState("");
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (open) { setTicked(new Set(components.map((component) => component.id))); setName(""); setBlurb(""); setError(""); } }, [open, components]);

  const chosen = components.filter((component) => ticked.has(component.id));
  const broken = chosen.filter((component) => problems(component).length > 0);
  const flip = (id: string) => setTicked((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const submit = async () => {
    setBusy(true); setError("");
    try { await onSave(name.trim(), blurb.trim(), chosen); } catch (failure) { setError(failure instanceof Error ? failure.message : "저장하지 못했습니다"); } finally { setBusy(false); }
  };

  return (
    <Modal open={open} returnFocus={returnFocus} onRequestClose={onClose} style={{ width: 520 }}>
      <Modal.Header title="템플릿으로 저장" onRequestClose={onClose} />
      <Modal.Body>
        <div className="flex flex-col gap-4">
          <Field label="이름" required><Text value={name} placeholder="예: 웹 공격용" onChange={(_event: unknown, change: { value: string }) => setName(change.value)} /></Field>
          <Field label="설명"><Text value={blurb} placeholder="예: 웹 CWE만 남기고 재확인은 건너뛰게 함" onChange={(_event: unknown, change: { value: string }) => setBlurb(change.value)} /></Field>
          <Field label="포함할 구성 요소" required>
            <div className="flex flex-col gap-1">
              {components.map((component) => (
                <Checkbox key={component.id} checked={ticked.has(component.id)} onChange={() => flip(component.id)}>{component.name} <span className="text-muted-foreground">· {TYPE_LABEL[component.type]}</span></Checkbox>
              ))}
            </div>
          </Field>
          {broken.length > 0 && <Message type="warning">수정이 필요한 구성 요소는 저장할 수 없습니다: {broken.map((component) => component.name).join(", ")}</Message>}
          {error && <Message type="error">{error}</Message>}
        </div>
      </Modal.Body>
      <Modal.Footer>
        <Button appearance="secondary" label="취소" onClick={onClose} />
        <Button appearance="primary" label="저장" disabled={busy || !name.trim() || chosen.length === 0 || broken.length > 0} onClick={() => void submit()} />
      </Modal.Footer>
    </Modal>
  );
}
