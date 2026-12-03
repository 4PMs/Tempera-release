import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/shadcn/dialog";
import { Label } from "@/components/ui/shadcn/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/shadcn/select";
import { formatCompactTime } from "../../utils/format";
import { CASE_STATUS_LABEL, type Case } from "./caseFeed";

/**
 * Put alerts into an caseItem that is already going, or move them out of the one they are in. An alert is in one caseItem at a
 * time, so moving takes it out of the other (both record it). Closed cases are not offered: they are done.
 */
export function AddToCaseDialog({ open, onOpenChange, alertIds, fromId, onDone, onCreateNew }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  alertIds: string[];
  /** The caseItem the alerts are in now, when they are in one: it is left out of the choices and the action is a move. */
  fromId?: string | null;
  onDone: () => void;
  /** With no memo going, a way to make one instead of a dead end. */
  onCreateNew?: () => void;
}) {
  const [choices, setChoices] = useState<Case[] | null>(null);
  const [chosen, setChosen] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | false>(false);
  const [listFailed, setListFailed] = useState(false);

  useEffect(() => {
    if (!open) return;
    setChoices(null);
    setChosen("");
    setFailed(false);
    setListFailed(false);
    let stale = false;
    api.getCases().then((body: { cases: Case[] }) => { if (!stale) setChoices(body.cases.filter((item) => item.status !== "resolved" && item.case_id !== fromId)); }).catch(() => { if (!stale) setListFailed(true); });
    return () => { stale = true; };
  }, [open, fromId]);

  const submit = async () => {
    setBusy(true);
    setFailed(false);
    try {
      await api.addCaseAlerts(chosen, alertIds, true);
      onDone();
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
          <DialogTitle className="m-0">{fromId ? t("다른 경고 메모로 옮기기") : t("기존 경고 메모에 추가")}</DialogTitle>
          <DialogDescription className="m-0">{t("실행경고 {n}건", { n: alertIds.length })}</DialogDescription>
        </DialogHeader>
        <div className="grid gap-2">
          <Label htmlFor="caseItem-choice">{t("경고 메모 선택")}</Label>
          {choices == null && !listFailed ? (
            <p className="m-0 text-sm text-muted-foreground">{t("불러오는 중…")}</p>
          ) : choices != null && choices.length === 0 ? (
            <div className="flex items-center justify-between gap-3">
              <p className="m-0 text-sm text-muted-foreground">{t("진행 중인 경고 메모가 없습니다.")}</p>
              {onCreateNew && <Button type="button" size="sm" variant="outline" onClick={onCreateNew}>{t("새 경고 메모 만들기")}</Button>}
            </div>
          ) : (
            <Select value={chosen} onValueChange={setChosen}>
              <SelectTrigger id="caseItem-choice" className="w-full"><SelectValue placeholder={t("경고 메모 선택")} /></SelectTrigger>
              <SelectContent>
                {(choices ?? []).map((item) => (
                  <SelectItem key={item.case_id} value={item.case_id}>
                    <span className="truncate">{item.title}</span>
                    <span className="ml-2 shrink-0 text-xs tabular-nums text-muted-foreground">{[t(CASE_STATUS_LABEL[item.status]), item.alert_count != null ? t("실행경고 {n}건", { n: item.alert_count }) : null, item.updated_at ? formatCompactTime(item.updated_at, false) : null].filter(Boolean).join(" · ")}</span>
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
        </div>
        <p className="m-0 text-xs text-muted-foreground">{t("경고 메모에 넣은 경고는 신규 목록에서 빠지고, 이후 처리는 경고 메모에서 합니다")}</p>
        {(failed !== false || listFailed) && <p className="m-0 text-sm text-destructive">{listFailed ? t("경고 메모 목록을 불러오지 못했습니다.") : t("처리하지 못했습니다.")}{failed && <span className="mt-0.5 block text-xs text-muted-foreground">{failed}</span>}</p>}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>{t("취소")}</Button>
          <Button type="button" disabled={busy || !chosen} onClick={() => void submit()}>{fromId ? t("옮기기") : t("추가")}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
