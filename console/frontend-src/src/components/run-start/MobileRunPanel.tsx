import { useEffect, useMemo, useState } from "react";
import { api } from "@/api/client";
import { Button, Select } from "@/components/ui/kit";
import { Field } from "@/components/ui/field";
import { t } from "@/i18n";
import { buildMobileRunRequest, MOBILE_CHECKS, type MobileCheckId } from "./mobileRun";

type Enrollment = { device_ref: string; approved_packages: string[] };
type Environment = { name: string; display_name: string };

const DEVICE_REF = /^android-[a-f0-9]{16}$/;
const PACKAGE_NAME = /^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$/;

function isEnrollment(value: unknown): value is Enrollment {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return typeof row.device_ref === "string" && DEVICE_REF.test(row.device_ref)
    && Array.isArray(row.approved_packages)
    && row.approved_packages.every((item) => typeof item === "string" && PACKAGE_NAME.test(item));
}

export function MobileRunPanel({
  environments,
  start,
  onStarted,
}: {
  environments: Environment[];
  start: (requests: object[]) => Promise<string | undefined>;
  onStarted: () => void;
}) {
  const [enrollments, setEnrollments] = useState<Enrollment[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [deviceRef, setDeviceRef] = useState("");
  const [packageName, setPackageName] = useState("");
  const [environment, setEnvironment] = useState("");
  const [checkId, setCheckId] = useState<MobileCheckId>("profile");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");

  const loadEnrollments = () => {
    setLoading(true);
    setLoadError("");
    let active = true;
    const timeout = window.setTimeout(() => {
      if (active) {
        active = false;
        setLoadError(t("모바일 기기 등록 확인 시간이 초과됐습니다. Console을 다시 시작한 뒤 재시도하세요."));
        setLoading(false);
      }
    }, 8000);
    api.getMobileEnrollments().then((response) => {
      if (!Array.isArray(response.enrollments) || !response.enrollments.every(isEnrollment)) {
        throw new Error(t("모바일 기기 목록 응답 형식이 올바르지 않습니다."));
      }
      if (active) setEnrollments(response.enrollments);
    }).catch((error: unknown) => {
      if (active) setLoadError(error instanceof Error ? error.message : t("모바일 기기 목록을 불러오지 못했습니다."));
    }).finally(() => {
      window.clearTimeout(timeout);
      if (active) setLoading(false);
    });
    return () => { active = false; window.clearTimeout(timeout); };
  };

  useEffect(() => {
    return loadEnrollments();
  }, []);

  const selectedEnrollment = useMemo(
    () => enrollments.find((item) => item.device_ref === deviceRef),
    [deviceRef, enrollments],
  );
  const canStart = Boolean(
    !loading && !loadError && selectedEnrollment
    && selectedEnrollment.approved_packages.includes(packageName)
    && !submitting,
  );

  const submit = async () => {
    setSubmitError("");
    try {
      const request = buildMobileRunRequest(deviceRef, packageName, checkId, environment);
      setSubmitting(true);
      const failure = await start([request]);
      if (failure) {
        setSubmitError(failure);
        return;
      }
      onStarted();
    } catch (error) {
      setSubmitError(error instanceof Error ? error.message : t("모바일 Run을 시작하지 못했습니다."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="mx-auto flex w-full max-w-3xl flex-col gap-5 px-4 py-6 md:px-6" aria-labelledby="mobile-run-title">
      <div>
        <h2 id="mobile-run-title" className="m-0 text-lg font-semibold">{t("모바일 보안 점검")}</h2>
        <p className="mb-0 mt-2 text-sm leading-relaxed text-muted-foreground">
          {t("로컬에 등록된 Android 기기에서 승인된 앱의 읽기 전용 프로필만 확인합니다. ADB 일련번호는 콘솔로 전송되지 않습니다.")}
        </p>
      </div>

      {loading && <p role="status" className="m-0 text-sm text-muted-foreground">{t("등록된 모바일 기기를 확인하는 중…")}</p>}
      {loadError && <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-destructive"><span>{t("모바일 기기 목록을 불러오지 못했습니다: {message}", { message: loadError })}</span><Button appearance="secondary" label={t("다시 시도")} onClick={() => { void loadEnrollments(); }} /></div>}
      {!loading && !loadError && enrollments.length === 0 && (
        <p role="status" className="m-0 rounded-lg border border-border px-4 py-3 text-sm text-muted-foreground">
          {t("등록된 모바일 기기가 없습니다. TEMPERA_MOBILE_ENROLLMENTS_FILE에 승인된 기기와 패키지를 설정하세요.")}
        </p>
      )}

      {!loading && !loadError && enrollments.length > 0 && (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("승인된 Android 기기")} required>
              <Select value={deviceRef} aria-label={t("승인된 Android 기기")} onChange={(_event: unknown, change: { value?: string | number | boolean }) => {
                setDeviceRef(String(change.value ?? ""));
                setPackageName("");
              }}>
                <Select.Option value="" label={t("기기를 선택하세요")} />
                {enrollments.map((item) => <Select.Option key={item.device_ref} value={item.device_ref} label={item.device_ref} />)}
              </Select>
            </Field>
            <Field label={t("승인된 Android 앱")} required>
              <Select value={packageName} aria-label={t("승인된 Android 앱")} disabled={!selectedEnrollment} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setPackageName(String(change.value ?? ""))}>
                <Select.Option value="" label={t("앱을 선택하세요")} />
                {(selectedEnrollment?.approved_packages ?? []).map((item) => <Select.Option key={item} value={item} label={item} />)}
              </Select>
            </Field>
            <Field label={t("검사 항목")}>
              <Select value={checkId} aria-label={t("검사 항목")} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setCheckId(String(change.value) as MobileCheckId)}>
                {MOBILE_CHECKS.map((item) => <Select.Option key={item.id} value={item.id} label={t(item.label)} />)}
              </Select>
            </Field>
            <Field label={t("연결할 환경")}>
              <Select value={environment} aria-label={t("연결할 환경")} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setEnvironment(String(change.value ?? ""))}>
                <Select.Option value="" label={t("환경 연결 안 함")} />
                {environments.map((item) => <Select.Option key={item.name} value={item.name} label={item.display_name || item.name} />)}
              </Select>
            </Field>
          </div>
          {submitError && <p role="alert" className="m-0 text-sm text-destructive">{submitError}</p>}
          <div className="flex justify-end">
            <Button appearance="primary" label={submitting ? t("시작하는 중…") : t("모바일 Run 시작")} disabled={!canStart} onClick={() => void submit()} />
          </div>
        </>
      )}
    </section>
  );
}
