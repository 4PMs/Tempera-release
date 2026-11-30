import { getLang } from "../i18n/index.ts";
import { cweTitle } from "./cweNames.ts";

/** OWASP Top 10 (2021) in the words a Korean reader knows them by. */
const OWASP_KO: Record<string, string> = {
  A01: "접근 통제 실패",
  A02: "암호화 실패",
  A03: "인젝션",
  A04: "안전하지 않은 설계",
  A05: "보안 설정 오류",
  A06: "취약하고 오래된 구성요소",
  A07: "식별 및 인증 실패",
  A08: "소프트웨어 및 데이터 무결성 실패",
  A09: "보안 로깅 및 모니터링 실패",
  A10: "서버 측 요청 위조 (SSRF)",
};

/** MITRE ATT&CK technique names in Korean for the ones a web-application test reaches. Others keep the name the catalogue gave. */
const TECHNIQUE_KO: Record<string, string> = {
  T1190: "공개된 애플리케이션 악용",
  T1133: "외부 원격 서비스",
  T1078: "유효한 계정 사용",
  T1110: "무차별 대입 공격",
  "T1110.001": "비밀번호 추측",
  "T1110.003": "비밀번호 스프레이",
  "T1110.004": "크리덴셜 스터핑",
  T1059: "명령 및 스크립트 인터프리터",
  "T1059.004": "명령 및 스크립트 인터프리터: Unix Shell",
  "T1059.006": "명령 및 스크립트 인터프리터: Python",
  "T1059.007": "명령 및 스크립트 인터프리터: JavaScript",
  T1203: "클라이언트 실행 취약점 악용",
  T1505: "서버 소프트웨어 구성요소",
  "T1505.003": "웹 셸",
  T1552: "보안되지 않은 자격 증명",
  "T1552.001": "파일 속 자격 증명",
  T1555: "비밀번호 저장소의 자격 증명",
  T1539: "웹 세션 쿠키 탈취",
  T1550: "대체 인증 자료 사용",
  "T1550.001": "애플리케이션 접근 토큰",
  T1606: "웹 자격 증명 위조",
  "T1606.001": "웹 쿠키 위조",
  T1005: "로컬 시스템의 데이터 수집",
  T1530: "클라우드 저장소의 데이터",
  T1213: "정보 저장소의 데이터",
  T1083: "파일 및 디렉터리 탐색",
  T1082: "시스템 정보 탐색",
  T1087: "계정 탐색",
  T1046: "네트워크 서비스 탐색",
  T1595: "능동 스캐닝",
  "T1595.002": "취약점 스캐닝",
  "T1595.003": "워드리스트 스캐닝",
  T1592: "대상 호스트 정보 수집",
  T1071: "애플리케이션 계층 프로토콜",
  "T1071.001": "웹 프로토콜",
  T1105: "도구 반입",
  T1041: "C2 채널을 통한 유출",
  T1048: "대체 프로토콜을 통한 유출",
  T1068: "권한 상승 취약점 악용",
  T1189: "드라이브 바이 감염",
  T1566: "피싱",
  T1499: "서비스 거부 (엔드포인트)",
  T1565: "데이터 조작",
  "T1565.001": "저장된 데이터 조작",
  T1491: "변조",
  T1498: "서비스 거부 (네트워크)",
};

/** The one-line name of an OWASP category: Korean when the console is in Korean, else the one the catalogue gave. */
export function owaspTitle(id: string, given?: string | null): string | null {
  const [code = "", year = ""] = id.split(":");
  if (getLang() === "ko" && year === "2021" && OWASP_KO[code]) return OWASP_KO[code];
  return given && given !== id ? given : null;
}

export function techniqueTitle(id: string, given?: string | null): string | null {
  if (getLang() === "ko" && TECHNIQUE_KO[id]) return TECHNIQUE_KO[id];
  return given && given !== id ? given : null;
}

export { cweTitle };
