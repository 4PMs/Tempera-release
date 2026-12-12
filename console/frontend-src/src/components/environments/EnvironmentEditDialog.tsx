import { useEffect, useRef, useState, type ReactNode } from "react";
import { Plus, X } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Checkbox, Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/shadcn/dialog";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/shadcn/toggle-group";
import { api } from "../../api/client";
import { ConnectionTest } from "./ConnectionTest";
import { addressProblem } from "./RegisterEnvironmentDialog";
import { APPROVAL_LABEL, ASSET_LABEL, ASSET_TYPES, DAY_LABEL, STAGES, STAGE_LABEL, type ApprovalStatus, type Contact, type EnvironmentDetail, type Stage } from "./envModel";

const lines = (text: string) => [...new Set(text.split(/[\n,]/).map((item) => item.trim()).filter(Boolean))];
const ZONES = ["Asia/Seoul", "UTC", "Asia/Tokyo", "Europe/London", "America/New_York", "America/Los_Angeles"];

/** One group of fields, titled, the way Greenbone's target dialog groups hosts, exclusions, ports and credentials. */
function Group({ title, children }: { title: string; children: ReactNode }) {
  return <fieldset className="m-0 grid gap-3 border-0 border-t border-border p-0 pt-4 first:border-t-0 first:pt-0"><legend className="float-left mb-3 w-full p-0 text-sm font-semibold">{title}</legend>{children}</fieldset>;
}

type Failure = { error?: string; entries?: string[]; reason?: string };
const explain = (failure: Failure | undefined) => {
  if (!failure?.error) return t("저장하지 못했습니다.");
  if (failure.error === "invalid_scope_entries") return `${t("주소, CIDR, 범위, 호스트 이름이 아닌 항목이 있습니다")}: ${(failure.entries ?? []).join(", ")}`;
  if (failure.error === "invalid_ports") return `${t("포트 형식이 올바르지 않습니다")} (80,443,8000-8100): ${failure.reason ?? ""}`;
  if (failure.error === "invalid_window") return t("시험 가능 시간의 요일이나 시각이 올바르지 않습니다.");
  return t("저장하지 못했습니다.");
};

/** Edits everything an environment carries: its address and kind, the hosts and ports that may be tested and when, the approval, and whom to call. */
export function EnvironmentEditDialog({ detail, open, onOpenChange, onSaved }: { detail: EnvironmentDetail; open: boolean; onOpenChange: (open: boolean) => void; onSaved: (next: EnvironmentDetail) => void }) {
  const [address, setAddress] = useState("");
  const [tenant, setTenant] = useState("");
  const [assetType, setAssetType] = useState("web-app");
  const [stage, setStage] = useState<Stage>("lab");
  const [description, setDescription] = useState("");
  const [tags, setTags] = useState("");
  const [allowed, setAllowed] = useState("");
  const [excluded, setExcluded] = useState("");
  const [ports, setPorts] = useState("");
  const [notes, setNotes] = useState("");
  const [limited, setLimited] = useState(false);
  const [days, setDays] = useState<string[]>([]);
  const [start, setStart] = useState("09:00");
  const [end, setEnd] = useState("18:00");
  const [zone, setZone] = useState("Asia/Seoul");
  const [status, setStatus] = useState<ApprovalStatus>("draft");
  const [approvedBy, setApprovedBy] = useState("");
  const [approvedAt, setApprovedAt] = useState("");
  const [validFrom, setValidFrom] = useState("");
  const [validUntil, setValidUntil] = useState("");
  const [reference, setReference] = useState("");
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // Filled once, when the dialog opens for an environment, and never again while it stays open: the page behind it
  // re-reads the environment while a recon job runs, and a fresh `detail` object would otherwise put back the saved
  // approval status and drop a contact row that is still being typed into.
  const filledFor = useRef("");
  useEffect(() => {
    if (!open) { filledFor.current = ""; return; }
    if (filledFor.current === detail.name) return;
    filledFor.current = detail.name;
    const window = detail.scope.window;
    setAddress(detail.base_url); setTenant(detail.tenant); setAssetType(detail.asset_type === "docker" ? "container" : detail.asset_type); setStage(detail.stage); setDescription(detail.description); setTags(detail.tags.join(", "));
    setAllowed(detail.scope.allowed.join("\n")); setExcluded(detail.excluded_hosts.join("\n")); setPorts(detail.scope.ports); setNotes(detail.scope.notes);
    setLimited(Boolean(window?.days.length)); setDays((window?.days ?? [0, 1, 2, 3, 4]).map(String)); setStart(window?.start ?? "09:00"); setEnd(window?.end ?? "18:00"); setZone(window?.timezone ?? "Asia/Seoul");
    setStatus(detail.approval.status ?? "draft"); setApprovedBy(detail.approval.approved_by ?? ""); setApprovedAt(detail.approval.approved_at?.slice(0, 10) ?? ""); setValidFrom(detail.approval.valid_from?.slice(0, 10) ?? "");
    setValidUntil(detail.approval.valid_until?.slice(0, 10) ?? ""); setReference(detail.approval.reference ?? "");
    setContacts((detail.contacts ?? []).map((item) => ({ name: item.name ?? "", role: item.role ?? "", email: item.email ?? "", phone: item.phone ?? "" }))); setError("");
  }, [open, detail]);

  const addressError = address.trim() && addressProblem(address, assetType) ? t(assetType === "mobile-device" ? "기기 참조 형식이 올바르지 않습니다." : assetType === "mobile-application" ? "Android 패키지명 형식이 올바르지 않습니다." : "주소 형식이 올바르지 않습니다.") : "";
  const setContact = (index: number, patch: Partial<Contact>) => setContacts((current) => current.map((item, at) => (at === index ? { ...item, ...patch } : item)));
  const save = async () => {
    if (addressError || !address.trim() || busy) return;
    setBusy(true); setError("");
    const { status: code, body } = await api.updateEnvironment(detail.name, {
      base_url: address.trim(), tenant: tenant.trim(), asset_type: assetType, stage, description: description.trim(),
      tags: lines(tags).map((tag) => tag.replace(/^#/, "")), excluded_hosts: lines(excluded),
      scope: { allowed: lines(allowed), ports: ports.trim(), notes: notes.trim(), window: limited && days.length ? { days: days.map(Number), start, end, timezone: zone } : null },
      approval: { status, approved_by: approvedBy.trim(), approved_at: approvedAt, valid_from: validFrom, valid_until: validUntil, reference: reference.trim() },
      contacts: contacts.filter((item) => item.name.trim() || item.email.trim() || item.phone.trim()).map((item) => ({ name: item.name.trim(), role: item.role.trim(), email: item.email.trim(), phone: item.phone.trim() })),
    }).catch(() => ({ status: 0, body: {} }));
    setBusy(false);
    if (code === 200) { onSaved(body as EnvironmentDetail); onOpenChange(false); return; }
    setError(explain((body as { detail?: Failure }).detail));
  };

  return (
    <Dialog open={open} onOpenChange={(next) => { if (!busy) onOpenChange(next); }}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto p-5 sm:max-w-3xl sm:p-6">
        <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); void save(); }}>
          <DialogHeader><DialogTitle>{t("환경 편집")}: {detail.name}</DialogTitle></DialogHeader>

          <Group title={t("환경")}>
            <div className="grid gap-3 sm:grid-cols-[1.4fr_0.6fr]">
              <Field label={t("주소")} required hint={addressError || undefined}>
                <div className="flex flex-wrap items-start gap-2">
                  <Input className="w-auto min-w-0 flex-1 font-mono" value={address} maxLength={300} onChange={(event) => setAddress(event.target.value)} />
                  <ConnectionTest address={address} assetType={assetType} disabled={Boolean(addressError)} />
                </div>
              </Field>
              <Field label={t("단계")}>
                <Select value={stage} aria-label={t("단계")} onChange={(event) => setStage(event.target.value as Stage)}>{STAGES.map((item) => <option key={item} value={item}>{t(STAGE_LABEL[item])}</option>)}</Select>
              </Field>
            </div>
            <div className="grid gap-3 sm:grid-cols-[1fr_0.6fr_1fr]">
              <Field label={t("고객 / 테넌트")}><Input value={tenant} maxLength={120} onChange={(event) => setTenant(event.target.value)} /></Field>
              <Field label={t("자산 유형")}>
                <Select value={assetType} aria-label={t("자산 유형")} onChange={(event) => setAssetType(event.target.value)}>{ASSET_TYPES.map((item) => <option key={item.value} value={item.value}>{t(ASSET_LABEL[item.value] ?? item.value)}</option>)}</Select>
              </Field>
              <Field label={t("태그")}><Input value={tags} maxLength={500} placeholder="production, critical" onChange={(event) => setTags(event.target.value)} /></Field>
            </div>
            <Field label={t("설명")}><Input value={description} maxLength={500} onChange={(event) => setDescription(event.target.value)} /></Field>
          </Group>

          <Group title={t("대상 범위")}>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label={t("포함")} hint={t("주소, CIDR, 범위(10.0.0.1-20), 호스트 이름, *.도메인. 줄마다 하나")}><Textarea className="font-mono" rows={4} value={allowed} placeholder={"10.20.30.0/24\n*.acme.test"} onChange={(event) => setAllowed(event.target.value)} /></Field>
              <Field label={t("제외")}><Textarea className="font-mono" rows={4} value={excluded} placeholder={"10.20.30.50\n10.20.31.0/24"} onChange={(event) => setExcluded(event.target.value)} /></Field>
            </div>
            <div className="grid gap-3 sm:grid-cols-[0.8fr_1.2fr]">
              <Field label={t("허용 포트")} hint={t("비우면 제한 없음")}><Input className="font-mono" value={ports} maxLength={200} placeholder="80,443,8000-8100" onChange={(event) => setPorts(event.target.value)} /></Field>
              <Field label={t("메모")}><Input value={notes} maxLength={1000} onChange={(event) => setNotes(event.target.value)} /></Field>
            </div>
          </Group>

          <Group title={t("시험 가능 시간")}>
            <Checkbox checked={limited} onChange={setLimited}>{t("시간을 제한합니다")}</Checkbox>
            {limited && (
              <div className="flex flex-wrap items-end gap-3">
                <Field label={t("요일")} as="div">
                  <ToggleGroup type="multiple" variant="outline" size="sm" value={days} onValueChange={setDays} aria-label={t("요일")}>
                    {DAY_LABEL.map((label, index) => <ToggleGroupItem key={index} value={String(index)} aria-label={t(label)}>{t(label)}</ToggleGroupItem>)}
                  </ToggleGroup>
                </Field>
                <Field label={t("시작")}><Input type="time" value={start} className="w-32" onChange={(event) => setStart(event.target.value)} /></Field>
                <Field label={t("종료")}><Input type="time" value={end} className="w-32" onChange={(event) => setEnd(event.target.value)} /></Field>
                <Field label={t("시간대")}>
                  <Input value={zone} list="environment-zones" className="w-44" onChange={(event) => setZone(event.target.value)} />
                  <datalist id="environment-zones">{ZONES.map((item) => <option key={item} value={item} />)}</datalist>
                </Field>
              </div>
            )}
          </Group>

          <Group title={t("승인")}>
            <div className="grid gap-3 sm:grid-cols-[0.7fr_1fr_0.8fr]">
              <Field label={t("상태")}>
                <Select value={status} aria-label={t("상태")} onChange={(event) => setStatus(event.target.value as ApprovalStatus)}>
                  {(["draft", "approved", "revoked"] as const).map((item) => <option key={item} value={item}>{t(APPROVAL_LABEL[item])}</option>)}
                </Select>
              </Field>
              <Field label={t("승인자")}><Input value={approvedBy} maxLength={120} onChange={(event) => setApprovedBy(event.target.value)} /></Field>
              <Field label={t("승인일")}><Input type="date" value={approvedAt} onChange={(event) => setApprovedAt(event.target.value)} /></Field>
            </div>
            <div className="grid gap-3 sm:grid-cols-[0.7fr_0.7fr_1.3fr]">
              <Field label={t("유효 시작")}><Input type="date" value={validFrom} onChange={(event) => setValidFrom(event.target.value)} /></Field>
              <Field label={t("유효 종료")}><Input type="date" value={validUntil} onChange={(event) => setValidUntil(event.target.value)} /></Field>
              <Field label={t("근거")} hint={t("계약, 작업 지시서, 티켓 번호")}><Input value={reference} maxLength={200} onChange={(event) => setReference(event.target.value)} /></Field>
            </div>
          </Group>

          <Group title={t("비상 연락처")}>
            {contacts.map((contact, index) => (
              <div key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_0.8fr_1.2fr_1fr_auto]">
                <Field label={index === 0 ? t("이름") : ""}><Input aria-label={t("이름")} value={contact.name} maxLength={120} onChange={(event) => setContact(index, { name: event.target.value })} /></Field>
                <Field label={index === 0 ? t("역할") : ""}><Input aria-label={t("역할")} value={contact.role} maxLength={120} onChange={(event) => setContact(index, { role: event.target.value })} /></Field>
                <Field label={index === 0 ? t("이메일") : ""}><Input aria-label={t("이메일")} type="email" value={contact.email} maxLength={200} onChange={(event) => setContact(index, { email: event.target.value })} /></Field>
                <Field label={index === 0 ? t("전화") : ""}><Input aria-label={t("전화")} value={contact.phone} maxLength={60} onChange={(event) => setContact(index, { phone: event.target.value })} /></Field>
                <Button type="button" variant="ghost" size="icon" aria-label={t("삭제")} onClick={() => setContacts((current) => current.filter((_, at) => at !== index))}><X /></Button>
              </div>
            ))}
            <Button type="button" variant="outline" size="sm" className="self-start justify-self-start" onClick={() => setContacts((current) => [...current, { name: "", role: "", email: "", phone: "" }])}><Plus />{t("연락처 추가")}</Button>
          </Group>

          {error && <p role="alert" className="m-0 text-sm text-destructive">{error}</p>}
          <DialogFooter><Button type="button" variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>{t("취소")}</Button><Button type="submit" disabled={busy || !address.trim() || Boolean(addressError)}>{t("저장")}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
