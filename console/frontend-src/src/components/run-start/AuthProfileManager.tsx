import { useCallback, useEffect, useRef, useState } from "react";
import { api, type AuthProfile } from "@/api/client";
import { t } from "@/i18n";
import { Field } from "@/components/ui/field";
import { Button, Message, Modal, Select, Text } from "@/components/ui/kit";

type Kind = "bearer" | "cookie" | "basic" | "header";
const KIND_LABEL: Record<Kind, string> = { bearer: "Bearer 토큰", cookie: "쿠키", basic: "기본 인증 (계정)", header: "헤더 직접 지정" };
const EMPTY = { token: "", cookie: "", username: "", password: "", header_name: "", value: "" };
const FIELDS: Record<Kind, Array<{ key: keyof typeof EMPTY; label: string; secret: boolean; placeholder?: string }>> = {
  bearer: [{ key: "token", label: "토큰", secret: true }],
  cookie: [{ key: "cookie", label: "쿠키", secret: true, placeholder: "session=…; token=…" }],
  basic: [{ key: "username", label: "아이디", secret: false }, { key: "password", label: "비밀번호", secret: true }],
  header: [{ key: "header_name", label: "헤더 이름", secret: false, placeholder: "X-Api-Key" }, { key: "value", label: "값", secret: true }],
};

/**
 * The credentials a Run can use against its target. A value is typed here once and goes to the gateway, which keeps it: it is not shown again, not
 * kept in this page after it is sent, and a Run only names the profile. What the list shows is the name, the kind and which headers it sets.
 */
export function AuthProfileManager({ open, onClose, onChanged }: { open: boolean; onClose: () => void; onChanged: () => void }) {
  const returnFocus = useRef<null>(null);
  const [profiles, setProfiles] = useState<AuthProfile[]>([]);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<Kind>("bearer");
  const [values, setValues] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => api.getAuthProfiles().then((body) => setProfiles(body.profiles)).catch(() => setProfiles([])), []);
  useEffect(() => { if (open) { void load(); setError(""); } }, [open, load]);

  const reset = () => { setName(""); setValues(EMPTY); };
  const save = async () => {
    setBusy(true); setError("");
    try {
      const sent = Object.fromEntries(FIELDS[kind].map((field) => [field.key, values[field.key]]));
      await api.putAuthProfile(name.trim(), { kind, ...sent });
      reset();
      await load();
      onChanged();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : t("저장하지 못했습니다"));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (target: string) => {
    setBusy(true); setError("");
    try { await api.deleteAuthProfile(target); await load(); onChanged(); }
    catch (failure) { setError(failure instanceof Error ? failure.message : t("삭제하지 못했습니다")); }
    finally { setBusy(false); }
  };
  const ready = name.trim() !== "" && FIELDS[kind].every((field) => values[field.key].trim() !== "");

  return (
    <Modal open={open} returnFocus={returnFocus} onRequestClose={onClose} style={{ width: 520 }}>
      <Modal.Header title={t("대상 인증 프로필")} onRequestClose={onClose} />
      <Modal.Body>
        <div className="flex flex-col gap-5">
          {profiles.length > 0 && (
            <ul className="m-0 list-none divide-y divide-border overflow-hidden rounded-lg border border-border p-0">
              {profiles.map((profile) => (
                <li key={profile.name} className="flex items-center gap-3 px-3 py-2 text-sm">
                  <span className="min-w-0 flex-1 truncate font-mono text-xs">{profile.name}</span>
                  <span className="shrink-0 text-xs text-muted-foreground">{t(KIND_LABEL[profile.kind as Kind] ?? profile.kind)}</span>
                  <Button appearance="subtle" label={t("삭제")} disabled={busy} onClick={() => void remove(profile.name)} />
                </li>
              ))}
            </ul>
          )}
          <div className="flex flex-col gap-4">
            <Field label={t("프로필 이름")} required><Text value={name} placeholder="admin" autoComplete="off" onChange={(_event: unknown, change: { value: string }) => setName(change.value)} /></Field>
            <Field label={t("종류")}>
              <Select value={kind} onChange={(_event: unknown, change: { value?: string | number | boolean }) => { setKind(String(change.value) as Kind); setValues(EMPTY); }}>
                {(Object.keys(KIND_LABEL) as Kind[]).map((key) => <Select.Option key={key} value={key} label={t(KIND_LABEL[key])} />)}
              </Select>
            </Field>
            {FIELDS[kind].map((field) => (
              <Field key={field.key} label={t(field.label)} required>
                <Text type={field.secret ? "password" : "text"} autoComplete="off" value={values[field.key]} placeholder={field.placeholder} onChange={(_event: unknown, change: { value: string }) => setValues({ ...values, [field.key]: change.value })} />
              </Field>
            ))}
            <p className="m-0 text-xs text-muted-foreground">{t("저장한 값은 다시 볼 수 없습니다. 게이트웨이가 대상으로 보내는 요청에 붙입니다")}</p>
          </div>
          {error && <Message type="error">{error}</Message>}
        </div>
      </Modal.Body>
      <Modal.Footer>
        <Button appearance="secondary" label={t("닫기")} onClick={onClose} />
        <Button appearance="primary" label={t("저장")} disabled={busy || !ready} onClick={() => void save()} />
      </Modal.Footer>
    </Modal>
  );
}
