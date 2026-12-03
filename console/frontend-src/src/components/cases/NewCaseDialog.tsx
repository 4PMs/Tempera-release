import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/shadcn/dialog";
import { Label } from "@/components/ui/shadcn/label";
import { Textarea } from "@/components/ui/shadcn/textarea";

const TITLE_LIMIT = 200;
const NOTE_LIMIT = 4000;

/**
 * The form that makes an caseItem from alerts: a name (filled in from the alerts, so it can be accepted as it is) and an optional
 * description. Name and description are the fields Kibana's create-case form asks for first.
 */
export function NewCaseDialog({ open, onOpenChange, defaultTitle, count, skipped = 0, onCreate }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  defaultTitle: string;
  count: number;
  /** Alerts that were chosen but are in a memo already, so are left out. */
  skipped?: number;
  onCreate: (title: string, description: string) => Promise<void>;
}) {
  const [title, setTitle] = useState(defaultTitle);
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | false>(false);

  useEffect(() => {
    if (!open) return;
    setTitle(defaultTitle);
    setDescription("");
    setFailed(false);
  }, [open, defaultTitle]);

  const submit = async () => {
    if (!title.trim()) return;
    setBusy(true);
    setFailed(false);
    try {
      await onCreate(title.trim(), description.trim());
      onOpenChange(false);
    } catch (error) {
      setFailed(error instanceof Error ? error.message : "");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="m-0">{t("경고 메모 만들기")}</DialogTitle>
          <DialogDescription className="m-0">{skipped > 0 ? t("실행경고 {n}건 · {m}건은 이미 경고 메모에 있어 뺐습니다", { n: count, m: skipped }) : t("실행경고 {n}건", { n: count })}</DialogDescription>
        </DialogHeader>
        <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
          <div className="grid gap-2">
            <div className="flex items-baseline justify-between"><Label htmlFor="caseItem-title">{t("이름")}</Label>{title.length >= TITLE_LIMIT * 0.8 && <span className="text-xs tabular-nums text-muted-foreground">{title.length} / {TITLE_LIMIT}</span>}</div>
            <Input id="caseItem-title" value={title} maxLength={TITLE_LIMIT} onChange={(event) => setTitle(event.target.value)} autoFocus />
          </div>
          <div className="grid gap-2">
            <div className="flex items-baseline justify-between"><Label htmlFor="caseItem-description">{t("설명")}</Label>{description.length >= NOTE_LIMIT * 0.8 && <span className="text-xs tabular-nums text-muted-foreground">{description.length} / {NOTE_LIMIT}</span>}</div>
            <Textarea id="caseItem-description" value={description} maxLength={NOTE_LIMIT} rows={4} onChange={(event) => setDescription(event.target.value)} />
          </div>
          <p className="m-0 text-xs text-muted-foreground">{t("경고 메모에 넣은 경고는 신규 목록에서 빠지고, 이후 처리는 경고 메모에서 합니다")}</p>
          {failed !== false && <p className="m-0 text-sm text-destructive">{t("처리하지 못했습니다.")}{failed && <span className="mt-0.5 block text-xs text-muted-foreground">{failed}</span>}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>{t("취소")}</Button>
            <Button type="submit" disabled={busy || !title.trim()}>{t("만들기")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
