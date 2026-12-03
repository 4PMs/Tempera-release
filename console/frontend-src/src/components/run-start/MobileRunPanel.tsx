import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { Field } from "../ui/field";
import { Button, Select, TextArea } from "../ui/kit";
import type { EnvironmentTarget } from "./useRunForm";

type Enrollment = { device_ref: string; approved_packages: string[] };
type Target = { device_ref: string; package_name: string; label: string };
type Asset = { id: string; name: string; asset_type: string; address?: string | null };
type AssetLink = { id: string; from_asset_id: string; to_asset_id: string; label: string };

/** Minimal functional mobile entry point. The visual workflow can be refined later. */
export function MobileRunPanel({ environments, onStart }: { environments: EnvironmentTarget[]; onStart: (request: object) => Promise<string | undefined> }) {
  const [environment, setEnvironment] = useState("");
  const [enrollments, setEnrollments] = useState<Enrollment[]>([]);
  const [targets, setTargets] = useState<Target[]>([]);
  const [deviceRef, setDeviceRef] = useState("");
  const [packageName, setPackageName] = useState("");
  const [selected, setSelected] = useState("");
  const [instruction, setInstruction] = useState("앱의 보안 설정을 점검해줘");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const packages = useMemo(() => enrollments.find((item) => item.device_ref === deviceRef)?.approved_packages ?? [], [deviceRef, enrollments]);
  const refreshEnrollments = () => api.getMobileEnrollments().then((body) => {
    const next = Array.isArray(body.enrollments) ? body.enrollments : [];
    setEnrollments(next); setDeviceRef((current) => next.some((item) => item.device_ref === current) ? current : next[0]?.device_ref ?? "");
  }).catch(() => setEnrollments([]));
  const refreshTargets = async (name = environment) => {
    if (!name) { setTargets([]); return Promise.resolve(); }
    try {
      const [assets, links] = await Promise.all([api.getEnvironmentAssets(name), api.getEnvironmentAssetLinks(name)]);
      const byId = new Map((Array.isArray(assets) ? assets : [] as Asset[]).map((item: Asset) => [item.id, item]));
      const allowed = new Set(enrollments.flatMap((item) => item.approved_packages.map((packageName) => `${item.device_ref}|${packageName}`)));
      const next = (Array.isArray(links) ? links : [] as AssetLink[]).flatMap((link: AssetLink) => {
        const left = byId.get(link.from_asset_id); const right = byId.get(link.to_asset_id);
        const device = left?.asset_type === "mobile-device" ? left : right?.asset_type === "mobile-device" ? right : undefined;
        const application = left?.asset_type === "mobile-application" ? left : right?.asset_type === "mobile-application" ? right : undefined;
        if (!device?.address || !application?.address || !allowed.has(`${device.address}|${application.address}`)) return [];
        return [{ device_ref: device.address, package_name: application.address, label: `${device.name} · ${application.name}` }];
      });
      setTargets(next); setSelected((current) => next.some((item) => `${item.device_ref}|${item.package_name}` === current) ? current : next[0] ? `${next[0].device_ref}|${next[0].package_name}` : "");
    } catch { setTargets([]); }
  };
  useEffect(() => { void refreshEnrollments(); }, []);
  useEffect(() => { if (!packageName || !packages.includes(packageName)) setPackageName(packages[0] ?? ""); }, [packages, packageName]);
  useEffect(() => { void refreshTargets(); }, [environment, enrollments]);

  const register = async () => {
    if (!environment || !deviceRef || !packageName) return;
    setBusy(true); setError("");
    try {
      const [savedAssets, savedLinks] = await Promise.all([api.getEnvironmentAssets(environment), api.getEnvironmentAssetLinks(environment)]);
      const assets = Array.isArray(savedAssets) ? savedAssets as Asset[] : [];
      const links = Array.isArray(savedLinks) ? savedLinks as AssetLink[] : [];
      let device = assets.find((item) => item.asset_type === "mobile-device" && item.address === deviceRef);
      if (!device) {
        const id = `mobile-device-${deviceRef.slice(-16)}`;
        await api.createEnvironmentAsset(environment, { id, name: `Android ${deviceRef.slice(-6)}`, asset_type: "mobile-device", address: deviceRef, description: "로컬 등록 Android 기기", platform: "android" });
        device = { id, name: `Android ${deviceRef.slice(-6)}`, asset_type: "mobile-device", address: deviceRef };
      }
      let application = assets.find((item) => item.asset_type === "mobile-application" && item.address === packageName);
      if (!application) {
        const id = `mobile-app-${crypto.randomUUID().replaceAll("-", "")}`;
        await api.createEnvironmentAsset(environment, { id, name: packageName, asset_type: "mobile-application", address: packageName, description: "승인된 읽기 전용 모바일 점검 대상", platform: "android" });
        application = { id, name: packageName, asset_type: "mobile-application", address: packageName };
      }
      const linked = links.some((link) => (link.from_asset_id === device!.id && link.to_asset_id === application!.id) || (link.from_asset_id === application!.id && link.to_asset_id === device!.id));
      if (!linked) await api.createEnvironmentAssetLink(environment, { id: `mobile-link-${crypto.randomUUID().replaceAll("-", "")}`, from_asset_id: device.id, to_asset_id: application.id, label: "installed-on" });
      await refreshTargets();
    }
    catch (reason) { setError(reason instanceof Error ? reason.message : "모바일 자산을 등록하지 못했습니다."); }
    finally { setBusy(false); }
  };
  const start = async () => {
    const [chosenDevice, chosenPackage] = selected.split("|");
    if (!environment || !chosenDevice || !chosenPackage || !instruction.trim()) return;
    setBusy(true); setError("");
    try {
      const failure = await onStart({ model: "mobile-local", provider: "local", environment, initial_instruction: instruction.trim(), mobile: { device_ref: chosenDevice, package_name: chosenPackage } });
      if (failure) setError(failure);
    } finally { setBusy(false); }
  };

  return <div className="space-y-3 rounded-lg border border-dashed p-4" aria-label="모바일 앱 점검">
    <div><strong className="text-sm">모바일 앱 점검</strong><p className="m-0 mt-1 text-xs text-muted-foreground">로컬에 등록된 Android 기기와 승인 앱만 읽기 전용으로 점검합니다.</p></div>
    {error && <p role="alert" className="m-0 text-xs text-destructive">{error}</p>}
    <Field label="환경"><Select value={environment} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setEnvironment(String(change.value ?? ""))}><Select.Option value="" label="환경 선택" />{environments.map((item) => <Select.Option key={item.name} value={item.name} label={item.display_name || item.name} />)}</Select></Field>
    <div className="grid gap-3 md:grid-cols-2"><Field label="로컬 등록 기기"><Select value={deviceRef} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setDeviceRef(String(change.value ?? ""))}><Select.Option value="" label="기기 선택" />{enrollments.map((item) => <Select.Option key={item.device_ref} value={item.device_ref} label={item.device_ref} />)}</Select></Field><Field label="승인 앱"><Select value={packageName} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setPackageName(String(change.value ?? ""))}><Select.Option value="" label="앱 선택" />{packages.map((item) => <Select.Option key={item} value={item} label={item} />)}</Select></Field></div>
    <Button appearance="secondary" disabled={busy || !environment || !deviceRef || !packageName} onClick={() => void register()} label="모바일 자산 등록" />
    <Field label="실행 대상"><Select value={selected} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setSelected(String(change.value ?? ""))}><Select.Option value="" label="등록된 모바일 자산 선택" />{targets.map((item) => <Select.Option key={`${item.device_ref}|${item.package_name}`} value={`${item.device_ref}|${item.package_name}`} label={item.label} />)}</Select></Field>
    <Field label="점검 요청"><TextArea value={instruction} onChange={(_event: unknown, change: { value: string }) => setInstruction(change.value)} placeholder="예: 백업 설정과 외부 노출 컴포넌트를 확인해줘" /></Field>
    <Button disabled={busy || !selected || !instruction.trim()} onClick={() => void start()} label="모바일 점검 시작" />
  </div>;
}
