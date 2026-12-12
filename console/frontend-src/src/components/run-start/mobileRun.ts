export type MobileCheckId =
  | "profile"
  | "backup_config"
  | "debuggable"
  | "exported_components"
  | "permissions"
  | "target_sdk"
  | "static_code";

export const MOBILE_CHECKS: { id: MobileCheckId; label: string; instruction: string }[] = [
  { id: "profile", label: "전체 앱 프로필", instruction: "앱 보안 프로필을 읽기 전용으로 확인해줘" },
  { id: "backup_config", label: "백업 설정", instruction: "백업 설정만 확인해줘" },
  { id: "debuggable", label: "디버그 설정", instruction: "디버그 설정만 확인해줘" },
  { id: "exported_components", label: "외부 노출 컴포넌트", instruction: "외부 노출 컴포넌트만 확인해줘" },
  { id: "permissions", label: "요청 권한", instruction: "요청 권한만 확인해줘" },
  { id: "target_sdk", label: "대상 SDK", instruction: "대상 SDK 설정만 확인해줘" },
  { id: "static_code", label: "정적 코드 신호", instruction: "앱 코드 신호만 읽기 전용으로 확인해줘" },
];

export function buildMobileRunRequest(
  deviceRef: string,
  packageName: string,
  checkId: MobileCheckId,
  environment?: string,
  livePreview = false,
) {
  if (!/^android-[a-f0-9]{16}$/.test(deviceRef)) {
    throw new Error("모바일 기기 참조가 올바르지 않습니다.");
  }
  if (!/^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$/.test(packageName)) {
    throw new Error("Android 패키지 이름이 올바르지 않습니다.");
  }
  const check = MOBILE_CHECKS.find((item) => item.id === checkId);
  if (!check) throw new Error("지원하지 않는 모바일 검사입니다.");

  return {
    ...(environment ? { environment } : {}),
    mobile: { device_ref: deviceRef, package_name: packageName, live_preview: livePreview },
    initial_instruction: check.instruction,
  };
}
