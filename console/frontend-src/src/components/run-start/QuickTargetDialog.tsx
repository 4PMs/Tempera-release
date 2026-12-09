import { useEffect, useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/shadcn/dialog";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { t } from "@/i18n";
import { addressProblem } from "../environments/RegisterEnvironmentDialog";
import { setTargetAsker } from "./quickTarget";

/** A quick Run with no environment yet asks for one address; the environment is registered from it and the Run goes on. */
export function QuickTargetDialog() {
  type Settle = (address: string | null) => void;
  const [pending, setPending] = useState<Settle | null>(null);
  const [address, setAddress] = useState("");
  useEffect(() => setTargetAsker(() => new Promise<string | null>((resolve) => {
    setAddress("");
    setPending((current: Settle | null): Settle => {
      current?.(null);
      return (value: string | null) => { setPending(null); resolve(value); };
    });
  })), []);
  if (!pending) return null;
  const problem = address.trim() !== "" && addressProblem(address);
  const ready = address.trim() !== "" && !problem;
  return (
    <Dialog open onOpenChange={(open) => { if (!open) pending(null); }}>
      <DialogContent className="p-5 sm:max-w-md sm:p-6">
        <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); if (ready) pending(address.trim()); }}>
          <DialogHeader className="gap-1.5">
            <DialogTitle>{t("점검할 주소")}</DialogTitle>
            <DialogDescription>{t("등록된 환경이 없습니다. 주소를 입력하면 환경으로 등록하고 Run을 만듭니다.")}</DialogDescription>
          </DialogHeader>
          <Field label={t("주소")} required hint={problem ? t("주소 형식이 올바르지 않습니다.") : undefined}>
            <Input className="font-mono" value={address} maxLength={300} autoFocus placeholder="https://example.com" onChange={(event) => setAddress(event.target.value)} />
          </Field>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => pending(null)}>{t("취소")}</Button>
            <Button type="submit" disabled={!ready}>{t("등록하고 만들기")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
