import { getLang } from "../i18n/index.ts";

/**
 * Official MITRE CWE titles, for the weaknesses whose catalogue entry only carries the id. The backend's name wins when it has one;
 * this fills the gap so a weakness is never shown as a bare number.
 */
const CWE_TITLES: Record<string, string> = {
  "CWE-20": "Improper Input Validation",
  "CWE-22": "Improper Limitation of a Pathname to a Restricted Directory ('Path Traversal')",
  "CWE-77": "Improper Neutralization of Special Elements used in a Command ('Command Injection')",
  "CWE-78": "Improper Neutralization of Special Elements used in an OS Command ('OS Command Injection')",
  "CWE-79": "Improper Neutralization of Input During Web Page Generation ('Cross-site Scripting')",
  "CWE-89": "Improper Neutralization of Special Elements used in an SQL Command ('SQL Injection')",
  "CWE-94": "Improper Control of Generation of Code ('Code Injection')",
  "CWE-200": "Exposure of Sensitive Information to an Unauthorized Actor",
  "CWE-285": "Improper Authorization",
  "CWE-287": "Improper Authentication",
  "CWE-306": "Missing Authentication for Critical Function",
  "CWE-312": "Cleartext Storage of Sensitive Information",
  "CWE-326": "Inadequate Encryption Strength",
  "CWE-327": "Use of a Broken or Risky Cryptographic Algorithm",
  "CWE-347": "Improper Verification of Cryptographic Signature",
  "CWE-352": "Cross-Site Request Forgery (CSRF)",
  "CWE-434": "Unrestricted Upload of File with Dangerous Type",
  "CWE-502": "Deserialization of Untrusted Data",
  "CWE-611": "Improper Restriction of XML External Entity Reference",
  "CWE-639": "Authorization Bypass Through User-Controlled Key",
  "CWE-798": "Use of Hard-coded Credentials",
  "CWE-862": "Missing Authorization",
  "CWE-863": "Incorrect Authorization",
  "CWE-918": "Server-Side Request Forgery (SSRF)",
  "CWE-1021": "Improper Restriction of Rendered UI Layers or Frames",
};

/** The title of a weakness: in Korean the one-line Korean description when there is one, else the one the catalogue gave if it is more than the id, else the official one, else nothing. */
export function cweTitle(id: string, given?: string | null): string | null {
  if (getLang() === "ko" && CWE_TITLES_KO[id]) return CWE_TITLES_KO[id];
  if (given && given !== id) return given;
  return CWE_TITLES[id] ?? null;
}

/** A one-line description in Korean for the same weaknesses, in the words a reader would use. Shown when the console is in Korean. */
const CWE_TITLES_KO: Record<string, string> = {
  "CWE-20": "입력값 검증 미흡",
  "CWE-22": "허용 범위를 벗어난 경로 접근",
  "CWE-77": "입력이 명령어로 실행되는 명령 인젝션",
  "CWE-78": "입력이 OS 명령어로 실행되는 OS 명령 인젝션",
  "CWE-79": "입력이 웹 페이지에 그대로 출력되는 크로스 사이트 스크립팅(XSS)",
  "CWE-89": "입력이 SQL 질의에 섞이는 SQL 인젝션",
  "CWE-94": "입력이 코드로 실행되는 코드 인젝션",
  "CWE-200": "권한 없는 사용자에게 민감 정보 노출",
  "CWE-285": "부적절한 권한 검사",
  "CWE-287": "부적절한 인증",
  "CWE-306": "중요 기능에 인증이 없음",
  "CWE-312": "민감 정보를 암호화 없이 평문으로 저장",
  "CWE-326": "암호화 강도 부족",
  "CWE-327": "취약하거나 위험한 암호 알고리즘 사용",
  "CWE-347": "암호 서명 검증 미흡",
  "CWE-352": "사용자 모르게 요청이 전송되는 CSRF",
  "CWE-434": "위험한 유형의 파일 업로드를 제한하지 않음",
  "CWE-502": "신뢰할 수 없는 데이터의 역직렬화",
  "CWE-611": "XML 외부 개체(XXE) 참조 제한 미흡",
  "CWE-639": "사용자가 바꿀 수 있는 키로 권한 우회 (IDOR)",
  "CWE-798": "하드코딩된 자격 증명 사용",
  "CWE-862": "권한 검사 누락",
  "CWE-863": "잘못된 권한 검사",
  "CWE-918": "서버가 공격자가 지정한 주소로 요청을 보내는 SSRF",
  "CWE-1021": "화면 레이어·프레임 제한 미흡 (클릭재킹)",
};
