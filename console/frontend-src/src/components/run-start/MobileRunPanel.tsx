import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "@/api/client";
import { Select } from "@/components/ui/kit";
import { Input } from "@/components/ui/input";
import { Button as ActionButton } from "@/components/ui/button";
import { Checkbox, Field } from "@/components/ui/field";
import { RunFormSection as Section } from "./RunFormSection";
import { t } from "@/i18n";
import { buildMobileRunRequest, MOBILE_CHECKS, type MobileCheckId } from "./mobileRun";

type Enrollment = { device_ref: string; approved_packages: string[] };
type Emulator = { device_ref: string; packages: string[] };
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
  kindSwitch,
  start,
  onStarted,
  started,
}: {
  environments: Environment[];
  kindSwitch: ReactNode;
  start: (requests: object[]) => Promise<string | undefined>;
  onStarted: () => void;
  started: boolean;
}) {
  const [enrollments, setEnrollments] = useState<Enrollment[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [deviceRef, setDeviceRef] = useState("");
  const [packageName, setPackageName] = useState("");
  const [environment, setEnvironment] = useState("");
  const [checkId, setCheckId] = useState<MobileCheckId>("profile");
  const [livePreview, setLivePreview] = useState(true);
  const [authorized, setAuthorized] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const onAuthorized = (next: boolean) => { setAuthorized(next); if (next) setAttempted(true); };
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [emulators, setEmulators] = useState<Emulator[]>([]);
  const [discovering, setDiscovering] = useState(false);
  const [enrolling, setEnrolling] = useState(false);
  const [candidateRef, setCandidateRef] = useState("");
  const [candidatePackage, setCandidatePackage] = useState("");
  const [packageQuery, setPackageQuery] = useState("");
  const [enrollmentError, setEnrollmentError] = useState("");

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
    && authorized && !submitting && !started,
  );
  const ready = Boolean(!loading && !loadError && selectedEnrollment && selectedEnrollment.approved_packages.includes(packageName));
  const check = MOBILE_CHECKS.find((item) => item.id === checkId);

  const submit = async () => {
    if (!canStart) return;
    setSubmitError("");
    try {
      const request = buildMobileRunRequest(deviceRef, packageName, checkId, environment, livePreview);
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

  const empty = !loading && !loadError && enrollments.length === 0;
  const candidate = emulators.find((item) => item.device_ref === candidateRef);
  const candidatePackages = useMemo(() => {
    const query = packageQuery.trim().toLowerCase();
    return (candidate?.packages ?? []).filter((item) => !query || item.toLowerCase().includes(query));
  }, [candidate?.packages, packageQuery]);
  const discover = async () => {
    setDiscovering(true); setEnrollmentError("");
    try { const result = await api.getMobileEmulators(); setEmulators(Array.isArray(result.emulators) ? result.emulators : []); }
    catch (error) { setEnrollmentError(error instanceof Error ? error.message : t("에뮬레이터를 찾지 못했습니다.")); }
    finally { setDiscovering(false); }
  };
  const enroll = async () => {
    if (!candidateRef || !candidatePackage) return;
    setEnrolling(true); setEnrollmentError("");
    try { await api.enrollMobileEmulator({ device_ref: candidateRef, package_name: candidatePackage }); await loadEnrollments(); setDeviceRef(candidateRef); setPackageName(candidatePackage); setEmulators([]); }
    catch (error) { setEnrollmentError(error instanceof Error ? error.message : t("에뮬레이터를 등록하지 못했습니다.")); }
    finally { setEnrolling(false); }
  };
  return (
    <form onSubmit={(event) => event.preventDefault()} className="mx-auto grid w-full max-w-[1440px] gap-5 px-4 pb-8 pt-4 md:px-6 @5xl:grid-cols-[minmax(0,1fr)_22rem]">
      <div className="flex min-w-0 flex-col gap-5">
        <Section id="section-address" title={t("대상")} step={1} need="required" showErrors={attempted} done={ready}
          status={ready ? null : loading ? t("확인하는 중…") : t("기기 선택 필요")} tone={loadError ? "attention" : undefined}>
          {kindSwitch}
          {loadError && <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-destructive"><span>{t("모바일 기기 목록을 불러오지 못했습니다: {message}", { message: loadError })}</span><ActionButton type="button" variant="outline" size="sm" onClick={() => { void loadEnrollments(); }}>{t("다시 시도")}</ActionButton></div>}
          {empty && (
            <div role="status" className="m-0 flex flex-col gap-2 rounded-lg border border-border px-4 py-3 text-sm text-muted-foreground">
              <span>{t("등록된 Android 기기가 없습니다. 바탕화면의 Tempera Mobile Lab을 실행하면 에뮬레이터와 연습 앱이 자동으로 준비됩니다.")}</span>
            </div>
          )}
          <div className="rounded-lg border border-border bg-muted/30 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2"><div><p className="m-0 text-sm font-medium">승인된 에뮬레이터 등록</p><p className="m-0 mt-1 text-xs text-muted-foreground">실행 중인 Android Emulator만 검색합니다. 실제 휴대폰은 이 화면에서 등록하지 않습니다.</p></div><ActionButton type="button" variant="outline" size="sm" disabled={discovering || enrolling} onClick={() => void discover()}>{discovering ? "검색 중…" : "에뮬레이터 검색"}</ActionButton></div>
            {emulators.length > 0 && <div className="mt-3 grid gap-3 sm:grid-cols-2"><Field label="에뮬레이터"><Select value={candidateRef} onChange={(_e: unknown, change: { value?: string | number | boolean }) => { setCandidateRef(String(change.value ?? "")); setCandidatePackage(""); setPackageQuery(""); }}><Select.Option value="" label="에뮬레이터를 선택하세요" />{emulators.map((item) => <Select.Option key={item.device_ref} value={item.device_ref} label={item.device_ref} />)}</Select></Field><Field label="승인할 앱"><div className="flex flex-col gap-2"><Input value={packageQuery} disabled={!candidate} placeholder="앱 패키지 검색 (예: owasp)" aria-label="앱 패키지 검색" onChange={(event) => { setPackageQuery(event.target.value); setCandidatePackage(""); }} /><Select value={candidatePackage} disabled={!candidate} onChange={(_e: unknown, change: { value?: string | number | boolean }) => setCandidatePackage(String(change.value ?? ""))}><Select.Option value="" label={candidate ? `${candidatePackages.length}개 앱 중 선택` : "앱을 선택하세요"} />{candidatePackages.map((item) => <Select.Option key={item} value={item} label={item} />)}</Select>{candidate && packageQuery && candidatePackages.length === 0 && <p className="m-0 text-xs text-muted-foreground">검색 결과가 없습니다.</p>}</div></Field><div className="sm:col-span-2"><ActionButton type="button" size="sm" disabled={!candidateRef || !candidatePackage || enrolling} onClick={() => void enroll()}>{enrolling ? "등록 중…" : "승인하고 등록"}</ActionButton></div></div>}
            {emulators.length === 0 && !discovering && <p className="mb-0 mt-3 text-xs text-muted-foreground">검색을 누르면 실행 중인 에뮬레이터가 여기에 표시됩니다.</p>}
            {enrollmentError && <p role="alert" className="mb-0 mt-3 text-xs text-destructive">{enrollmentError}</p>}
          </div>
          {!loading && !loadError && enrollments.length > 0 && (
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
              <Field label={t("연결할 환경")}>
                <Select value={environment} aria-label={t("연결할 환경")} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setEnvironment(String(change.value ?? ""))}>
                  <Select.Option value="" label={t("환경 연결 안 함")} />
                  {environments.map((item) => <Select.Option key={item.name} value={item.name} label={item.display_name || item.name} />)}
                </Select>
              </Field>
            </div>
          )}
        </Section>

        <Section id="section-target" title={t("검사 항목")} step={2} need="required" done status={check ? t(check.label) : null}>
          <Select value={checkId} aria-label={t("검사 항목")} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setCheckId(String(change.value) as MobileCheckId)}>
            {MOBILE_CHECKS.map((item) => <Select.Option key={item.id} value={item.id} label={t(item.label)} />)}
          </Select>
          <div className="mt-3 rounded-md border border-border bg-muted/30 px-3 py-2">
            <Checkbox checked={livePreview} onChange={setLivePreview}>{t("에뮬레이터 화면 스냅샷 포함")}</Checkbox>
            <p className="mb-0 mt-1 text-xs text-muted-foreground">{t("승인된 에뮬레이터에서만 앱 전면 화면을 짧게 갱신해 Run 증적으로 표시합니다. 실제 휴대폰 화면은 캡처하지 않습니다.")}</p>
          </div>
          <p className="m-0 mt-2 text-sm text-muted-foreground">{t("승인된 앱의 읽기 전용 프로필만 확인합니다. ADB 일련번호는 콘솔로 전송되지 않습니다.")}</p>
        </Section>
      </div>

      <aside className="flex h-fit flex-col gap-4 rounded-lg border border-border bg-card p-4 @5xl:sticky @5xl:top-4" aria-label={t("실행 요약")}>
        <dl className="m-0 flex flex-col gap-2">
          <div className="grid grid-cols-[5rem_minmax(0,1fr)] items-baseline gap-3"><dt className="text-xs text-muted-foreground">{t("대상")}</dt><dd className="m-0 min-w-0 break-all text-sm">{ready ? packageName : "—"}</dd></div>
          <div className="grid grid-cols-[5rem_minmax(0,1fr)] items-baseline gap-3"><dt className="text-xs text-muted-foreground">{t("기기")}</dt><dd className="m-0 min-w-0 break-all text-sm">{deviceRef || "—"}</dd></div>
          <div className="grid grid-cols-[5rem_minmax(0,1fr)] items-baseline gap-3"><dt className="text-xs text-muted-foreground">{t("검사 항목")}</dt><dd className="m-0 text-sm">{check ? t(check.label) : "—"}</dd></div>
        </dl>
        <div className="flex items-baseline justify-between border-t border-border pt-4">
          <span className="text-sm text-muted-foreground">{t("만들어지는 Run")}</span>
          <b className="text-xl font-medium tabular-nums">1</b>
        </div>
        <Checkbox checked={authorized} onChange={onAuthorized}>{t("이 기기와 앱을 점검할 권한이 있음을 확인합니다")}</Checkbox>
        {submitError && <p role="alert" className="m-0 text-sm text-destructive">{submitError}</p>}
        <ActionButton size="lg" disabled={!canStart} onClick={() => void submit()} className="w-full text-sm font-medium disabled:bg-muted disabled:text-muted-foreground disabled:opacity-100">{started ? t("시작했습니다 — Run을 여는 중…") : submitting ? t("시작하는 중…") : t("모바일 Run 시작")}</ActionButton>
        {!canStart && !submitting && <p className="m-0 text-xs text-muted-foreground">{started ? t("Run을 여는 중…") : !ready ? t("기기와 앱을 선택하면 시작할 수 있습니다") : t("권한 확인에 체크하면 시작할 수 있습니다")}</p>}
      </aside>
    </form>
  );
}
