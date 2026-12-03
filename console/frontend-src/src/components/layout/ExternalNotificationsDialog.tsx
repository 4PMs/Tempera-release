import { useEffect, useState, type ReactNode } from "react";
import { Plus, Send } from "@/components/ui/icons";
import { t } from "@/i18n";
import { api } from "@/api/client";
import { Button } from "@/components/ui/button";
import { confirm } from "@/components/ui/confirm";
import { Select } from "@/components/ui/kit";
import { formatCompactTime } from "../../utils/format";
import { SEVERITY_LABEL } from "../attack/caseMeta";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/shadcn/dialog";
import { Switch } from "@/components/ui/shadcn/switch";

type Channel = { channel_id:number; name:string; kind:string; enabled:boolean; config:Record<string, unknown>; mode:string; filter:{min_severity?:string}; rate_per_min:number; deliveries?:{pending:number;failed:number;last_sent_at?:string|null} };
type Setup = { settings:{enabled:boolean;public_base_url:string;digest_minutes:number}; channels:Channel[] };
const KIND_LABEL:Record<string,string>={slack:"Slack",discord:"Discord",telegram:"Telegram",email:"Email",webhook:"Webhook"};
const initial = (kind="slack") => ({ name:"", kind, enabled:true, mode:"realtime", min_severity:"high", rate_per_min:"", url:"", headers:"", bot_token:"", chat_id:"", host:"", port:"", sender:"", to:"", username:"", password:"", security:"starttls" });

export function ExternalNotificationsDialog({ open, onOpenChange }: { open:boolean; onOpenChange:(open:boolean)=>void }) {
  const [setup, setSetup] = useState<Setup>();
  const [settingsDraft, setSettingsDraft] = useState({ public_base_url:"", digest_minutes:"30" });
  const [draft, setDraft] = useState(initial());
  const [selected, setSelected] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = async () => { setError(""); try { const next=await api.getNotificationSetup() as Setup; setSetup(next); setSettingsDraft({ public_base_url:next.settings.public_base_url, digest_minutes:String(next.settings.digest_minutes) }); } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); } };
  useEffect(() => { if (open) void load(); }, [open]);
  const choose = (channel?:Channel) => {
    if (!channel) { setSelected(null); setDraft(initial()); return; }
    const cfg=channel.config; setSelected(channel.channel_id); setDraft({ ...initial(channel.kind), name:channel.name, kind:channel.kind, enabled:channel.enabled, mode:channel.mode, min_severity:channel.filter.min_severity ?? "", rate_per_min:channel.rate_per_min ? String(channel.rate_per_min) : "", ...Object.fromEntries(Object.entries(cfg).map(([key,value])=>[key, typeof value === "object" ? JSON.stringify(value) : String(value ?? "")])) });
  };
  const change = (key:string, value:string|boolean) => setDraft((now) => ({ ...now, [key]:value }));
  const config = () => {
    const out:Record<string,unknown>={};
    for (const key of ["url","bot_token","chat_id","host","port","sender","to","username","password","security"]) if (draft[key as keyof typeof draft] !== "") out[key]=draft[key as keyof typeof draft];
    if (draft.headers) out.headers=JSON.parse(draft.headers);
    return out;
  };
  const save = async () => { setBusy(true); setError(""); try { const body={name:draft.name,kind:draft.kind,enabled:draft.enabled,mode:draft.mode,rate_per_min:draft.rate_per_min ? Number(draft.rate_per_min) : 0,filter:{min_severity:draft.min_severity},config:config()}; const saved=selected==null ? await api.createNotificationChannel(body) : await api.updateNotificationChannel(selected,body); await load(); choose(saved as Channel); } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); } finally { setBusy(false); } };
  const remove = async () => { if (selected == null) return; setBusy(true); try { await api.deleteNotificationChannel(selected); choose(); await load(); } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); } finally { setBusy(false); } };
  const test = async () => { if (selected == null) return; setBusy(true); setError(""); try { await api.testNotificationChannel(selected); } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); } finally { setBusy(false); } };
  const saveSettings = async (enabled=setup?.settings.enabled) => { if (!setup || enabled === undefined) return; setBusy(true); try { const settings=await api.saveNotificationSettings({ enabled, public_base_url:settingsDraft.public_base_url, digest_minutes:Number(settingsDraft.digest_minutes) || 30 }); setSetup({ ...setup, settings }); setSettingsDraft({ public_base_url:settings.public_base_url, digest_minutes:String(settings.digest_minutes) }); } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); } finally { setBusy(false); } };
  const fields: [string, string, boolean][] = draft.kind === "telegram" ? [["bot_token","Bot token",true],["chat_id","Chat ID",false]] : draft.kind === "email" ? [["host","SMTP host",false],["port","Port",false],["sender","From",false],["to","To",false],["username","Username",false],["password","Password",true]] : [["url","Webhook URL",true]];
  const state = (channel: Channel) => [
    KIND_LABEL[channel.kind] ?? channel.kind,
    channel.deliveries?.last_sent_at ? `${t("마지막 전송")} ${formatCompactTime(channel.deliveries.last_sent_at, false)}` : null,
    channel.deliveries?.pending ? `${t("대기")} ${channel.deliveries.pending}` : null,
  ].filter(Boolean).join(" · ");
  const askRemove = async () => {
    if (selected == null) return;
    const ok = await confirm({ title: t("이 알림 채널을 삭제할까요?"), description: draft.name, confirmLabel: t("삭제"), destructive: true });
    if (ok) await remove();
  };
  const choice = (value: string, onChange: (next: string) => void, options: [string, string][], disabled = false) => (
    <Select value={value} disabled={disabled} onChange={(_event: unknown, change: { value?: string | number | boolean }) => onChange(String(change.value ?? ""))}>
      {options.map(([id, label]) => <Select.Option key={id} value={id} label={label} />)}
    </Select>
  );
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle className="m-0">{t("외부 알림 채널")}</DialogTitle>
          <DialogDescription className="m-0">{t("새 실행경고를 Slack, Discord, Telegram, 이메일 또는 Webhook으로 보냅니다.")}</DialogDescription>
        </DialogHeader>
        {!setup ? <p className="m-0 text-sm text-muted-foreground">{error || t("불러오는 중")}</p> : (
          <div className="grid gap-6 md:grid-cols-[16rem_minmax(0,1fr)]">
            <aside className="flex flex-col gap-5">
              <section className="flex flex-col gap-3">
                <div className="flex items-center justify-between">
                  <h3 className="m-0 text-xs font-medium text-muted-foreground">{t("전역 설정")}</h3>
                  <Switch checked={setup.settings.enabled} disabled={busy} onCheckedChange={(value) => void saveSettings(value)} aria-label={t("외부 알림 사용")} />
                </div>
                <Field label={t("콘솔 공개 주소 (알림 링크)")}><Input placeholder="https://console.example.com" value={settingsDraft.public_base_url} onChange={(e) => setSettingsDraft((now) => ({ ...now, public_base_url: e.target.value }))} /></Field>
                <Field label={t("다이제스트 간격 (분)")}><Input type="number" min="1" max="1440" value={settingsDraft.digest_minutes} onChange={(e) => setSettingsDraft((now) => ({ ...now, digest_minutes: e.target.value }))} /></Field>
                <Button type="button" size="sm" variant="outline" className="w-full" disabled={busy} onClick={() => void saveSettings()}>{t("전역 설정 저장")}</Button>
              </section>
              <section className="flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <h3 className="m-0 text-xs font-medium text-muted-foreground">{t("채널")}</h3>
                  <Button type="button" size="sm" variant="ghost" onClick={() => choose()}><Plus />{t("채널 추가")}</Button>
                </div>
                {setup.channels.map((channel) => (
                  <button key={channel.channel_id} type="button" onClick={() => choose(channel)} className={`w-full rounded-lg border p-2.5 text-left text-sm shadow-none ${selected === channel.channel_id ? "border-primary bg-accent" : "border-border bg-transparent hover:bg-accent"}`}>
                    <div className="flex justify-between gap-2"><span className="truncate font-medium">{channel.name}</span><span className={channel.enabled ? "text-xs" : "text-xs text-muted-foreground"}>{channel.enabled ? t("사용") : t("끔")}</span></div>
                    <div className="mt-1 text-xs text-muted-foreground">{state(channel)}{channel.deliveries?.failed ? <span className="text-destructive"> · {t("실패")} {channel.deliveries.failed}</span> : null}</div>
                  </button>
                ))}
              </section>
            </aside>
            <section className="grid content-start gap-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label={t("이름")}><Input value={draft.name} onChange={(e) => change("name", e.target.value)} /></Field>
                <Field label={t("채널 종류")}>{choice(draft.kind, (next) => { setSelected(null); setDraft(initial(next)); }, Object.entries(KIND_LABEL), selected !== null)}</Field>
              </div>
              <div className="grid gap-3 sm:grid-cols-3">
                <Field label={t("전송 방식")}>{choice(draft.mode, (next) => change("mode", next), [["realtime", t("즉시")], ["digest", t("묶음")]])}</Field>
                <Field label={t("최소 심각도")}>{choice(draft.min_severity, (next) => change("min_severity", next), [["", t("전체")], ...(["critical", "high", "low", "info"] as const).map((id): [string, string] => [id, t(SEVERITY_LABEL[id])])])}</Field>
                <Field label={t("분당 최대 전송 (0=제한 없음)")}><Input type="number" min="0" max="600" value={draft.rate_per_min} onChange={(e) => change("rate_per_min", e.target.value)} /></Field>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                {fields.map(([key, label, secret]) => <Field key={key} label={label}><Input type={secret ? "password" : "text"} value={draft[key as keyof typeof draft] as string} onChange={(e) => change(key, e.target.value)} /></Field>)}
              </div>
              {draft.kind === "email" && <Field label={t("보안")}>{choice(draft.security, (next) => change("security", next), [["starttls", "STARTTLS"], ["ssl", "SSL"], ["none", "None"]])}</Field>}
              {draft.kind === "webhook" && <Field label={t("추가 HTTP 헤더 (JSON, 선택)")}><Input placeholder='{"Authorization":"Bearer …"}' value={draft.headers} onChange={(e) => change("headers", e.target.value)} /></Field>}
              <label className="flex items-center gap-2 text-sm"><Switch checked={draft.enabled} onCheckedChange={(value) => change("enabled", value)} />{t("이 채널 사용")}</label>
              {error && <p role="alert" className="m-0 text-sm text-destructive">{error}</p>}
            </section>
          </div>
        )}
        <DialogFooter className="sm:justify-between">
          <div>{selected !== null && <Button type="button" variant="ghost" className="text-destructive hover:text-destructive" onClick={() => void askRemove()} disabled={busy}>{t("삭제")}</Button>}</div>
          <div className="flex flex-col-reverse gap-2 sm:flex-row">
            {selected !== null && <Button type="button" variant="outline" onClick={() => void test()} disabled={busy}><Send />{t("시험 전송")}</Button>}
            <Button type="button" onClick={() => void save()} disabled={busy || !draft.name.trim()}>{t("저장")}</Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Field({ label, children }: { label:string; children:ReactNode }) { return <label className="grid gap-1.5 text-sm"><span className="font-medium text-muted-foreground">{label}</span>{children}</label>; }
