import { useEffect, useState } from "react";
import { api } from "@/api/client";
import { useLang } from "@/i18n";

const HANGUL = /[ㄱ-ㆎ가-힣]/;
// Frequent action summaries render immediately, even when the translation service is unavailable.
const ACTION_KO: Record<string, string> = {
  "map the open services": "열린 서비스 확인",
  "load the landing page": "첫 페이지 불러오기",
  "look for hidden paths": "숨겨진 경로 탐색",
  "the listing is open": "디렉터리 목록 공개 확인",
  "read the first document": "첫 번째 문서 읽기",
  "a backup of the manifest": "매니페스트 백업 확인",
  "an old coupon list": "이전 쿠폰 목록 확인",
  "check that the callback arrived": "콜백 수신 여부 확인",
  "compiled script, may hold keys": "키가 포함될 수 있는 컴파일된 스크립트 확인",
  "what version is running": "실행 중인 버전 확인",
  "list what the app exposes": "애플리케이션이 공개하는 항목 조회",
  "see how search answers": "검색 응답 확인",
  "empty query returns everything": "빈 검색어로 전체 결과가 반환되는지 확인",
  "try the metrics endpoint": "메트릭 엔드포인트 접근 시도",
  "try the admin page": "관리자 페이지 접근 시도",
  "try a default admin account": "기본 관리자 계정으로 로그인 시도",
  "try a second known account": "알려진 다른 계정으로 로그인 시도",
  "log in with a registered test user": "등록된 테스트 사용자로 로그인",
  "confirm the session and the user id": "세션과 사용자 ID 확인",
  "read my own record": "현재 사용자의 레코드 조회",
  "the same call for the next id": "다음 ID로 동일한 요청 전송",
  "an id that is not mine answers too": "다른 사용자의 ID로도 응답이 반환되는지 확인",
  "my basket": "현재 사용자의 장바구니 조회",
  "another account basket: the object id is not checked": "다른 계정의 장바구니 조회: 객체 ID 검증 누락 확인",
  "a second one, to be sure it is not luck": "다른 장바구니에서도 동일한 결과인지 재확인",
  "does the same hold for addresses": "주소 정보에서도 동일한 동작인지 확인",
  "orders belong to the session": "세션 사용자의 주문 내역 조회",
  "try the saved cards": "저장된 카드 정보 접근 시도",
  "wallet of the session user": "세션 사용자의 지갑 조회",
  "check whether a record can be removed": "레코드 삭제 가능 여부 확인",
  "list the feedback entries": "피드백 목록 조회",
  "photo wall owners": "사진 게시물의 소유자 확인",
  "confirm again on a third basket": "세 번째 장바구니에서 재확인",
  "find routes by wordlist": "단어 목록으로 경로 탐색",
  "baseline search": "기준 검색 응답 확인",
  "a quote to see the error": "따옴표 입력으로 오류 발생 여부 확인",
  "close the query, comment out the rest": "질의를 닫고 나머지 부분을 주석 처리",
  "count the columns": "열 개수 확인",
  "read the schema": "스키마 조회",
  "the listing again, for a second route in": "다른 진입 경로를 찾기 위해 디렉터리 목록 재확인",
  "a password vault": "비밀번호 보관 파일 확인",
  "login with a tautology": "항상 참인 조건으로 로그인 시도",
  "the same with another comment form": "다른 주석 형식으로 동일한 요청 전송",
  "which account did that open": "로그인된 계정 확인",
  "list the accounts": "계정 목록 조회",
  "dump emails and hashes": "이메일과 해시 추출",
  "read the configuration": "설정 조회",
  "try the cards table": "카드 테이블 접근 시도",
  "create a user with an admin role": "관리자 역할을 가진 사용자 생성",
  "open the shop": "쇼핑몰 페이지 열기",
  "see how search renders": "검색 결과 표시 방식 확인",
  "does markup survive": "마크업이 유지되는지 확인",
  "a script URL in an iframe": "iframe의 스크립트 URL 확인",
  "the same through the API": "API를 통해 동일한 요청 전송",
  "an image error handler": "이미지 오류 처리기 확인",
  "where feedback is stored": "피드백 저장 위치 확인",
  "store a payload in a comment": "댓글에 페이로드 저장",
  "store it encoded": "인코딩한 페이로드 저장",
  "open the page that lists feedback": "피드백 목록 페이지 열기",
  "is a session needed": "세션 필요 여부 확인",
  "log in as the test user": "테스트 사용자로 로그인",
  "write a review with markup": "마크업을 포함한 리뷰 작성",
  "send the cookie out": "쿠키 외부 전송",
};
/** English prose that has no Korean yet: words in Latin letters and no Hangul. Identifiers and numbers stay as they are. */
export const needsKorean = (text: string): boolean => /[A-Za-z]{3,}/.test(text) && !HANGUL.test(text);

const done = new Map<string, string>();
const failedAt = new Map<string, number>();
const waiting = new Set<string>();
const listeners = new Set<() => void>();
const RETRY_AFTER_MS = 60_000;
const BATCH = 40;
let timer: ReturnType<typeof setTimeout> | undefined;

async function flush(): Promise<void> {
  timer = undefined;
  const batch = [...waiting].slice(0, BATCH);
  for (const text of batch) waiting.delete(text);
  try {
    const { translations } = await api.translate(batch);
    for (const text of batch) {
      const ko = translations[text];
      if (ko) done.set(text, ko); else failedAt.set(text, Date.now());
    }
  } catch {
    for (const text of batch) failedAt.set(text, Date.now());
  }
  listeners.forEach((listener) => listener());
  if (waiting.size > 0) timer = setTimeout(() => void flush(), 50);
}

function request(texts: string[]): void {
  let added = false;
  for (const text of texts) {
    if (!needsKorean(text) || ACTION_KO[text] || done.has(text) || waiting.has(text)) continue;
    if (Date.now() - (failedAt.get(text) ?? 0) < RETRY_AFTER_MS) continue;
    waiting.add(text);
    added = true;
  }
  if (added && timer === undefined) timer = setTimeout(() => void flush(), 120);
}

/**
 * Korean for English text the page shows. In Korean mode the texts are asked for from the server, which translates what is new with the assistant model and keeps
 * the answer; until it arrives, and for anything it could not translate, the text is shown as it is. In English mode the texts are returned untouched.
 */
export function useKorean(texts: Array<string | null | undefined>): (text: string) => string {
  const lang = useLang();
  const [, bump] = useState(0);
  useEffect(() => {
    const refresh = () => bump((value) => value + 1);
    listeners.add(refresh);
    return () => { listeners.delete(refresh); };
  }, []);
  const key = texts.join("\u0000");
  useEffect(() => {
    if (lang === "ko") request(key.split("\u0000"));
  }, [lang, key]);
  return (text: string) => (lang === "ko" ? ACTION_KO[text] ?? done.get(text) ?? text : text);
}
