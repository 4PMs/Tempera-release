export const IMPACT_LEVELS = ["치명", "높음", "중간", "낮음"] as const;
export type ImpactLevel = typeof IMPACT_LEVELS[number];

export const IMPACT_CATEGORIES = [
  { id: "data_breach",         label: "데이터 유출",   hint: "민감 정보, 자격 증명, 개인정보 접근" },
  { id: "service_disruption",  label: "서비스 중단",   hint: "가용성 손상, 비정상 종료, 성능 저하" },
  { id: "privilege_escalation",label: "권한 상승",     hint: "관리자 권한 획득, 계정 탈취" },
  { id: "content_tampering",   label: "콘텐츠 조작",   hint: "화면 변조, 데이터 무결성 위반" },
] as const;

export type ImpactLevels = Partial<Record<string, ImpactLevel>>;
