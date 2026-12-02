# 3. OSS 취약점 후보 결과 관리 및 제보 검토서 (Template)

> **주의**: 이 문서는 Tempera Run에서 나온 후보를 **연구자가 수동 검증하기 위한 내부 검토 양식**이다. `verification_status`가 `MANUALLY_VERIFIED`가 되기 전에는 절대 외부에 제보하지 않는다.

---

## 0. 상태 요약

- **후보 ID**: `<CANDIDATE-ID>`
- **현재 상태**: `UNVERIFIED_CANDIDATE` | `REJECTED_NON_VULN` | `REJECTED_DUPLICATE` | `REJECTED_NOT_REPRODUCIBLE` | `MANUALLY_VERIFIED`
- **제보 여부**: `DO_NOT_SUBMIT` (수동 검증 완료 전 기본값)

---

## 1. 대상 및 버전

- **프로젝트**: `<owner/repo>` (예: `paperless-ngx/paperless-ngx`)
- **검증 버전**: `<exact release tag>` (예: `v3.5.1`, `:latest` 표기 금지)
- **컨테이너 이미지 다이제스트**: `<image@sha256:...>`
- **실행 환경**: `http://127.0.0.1:<port>` (자체 소유 로컬 Docker 격리 환경, 합성 데이터만 사용)
- **비기본 설정 여부**: `<기본값 / 변경된 환경변수 목록>`

## 2. 연구 허용 정책

- **공식 보안 정책 URL**: `<SECURITY.md URL>`
- **비공개 신고 채널**: `<GitHub PVR URL 또는 공식 보안 이메일>`
- **지원 버전 해당 여부**: `<최신 지원 버전 일치 확인>`
- **AI 보조 연구 정책 준수 여부**:
  - AI 도구 사용 사실 공개 필요 여부: `<예/아니오>`
  - 연구자 직접 재현 및 코드 경로 확인 완료 여부: `<미완료 / 완료>`
  - `Common non-vulnerability categories` 해당 여부: `<해당 없음 / 해당 항목 명시>`

## 3. 정상 보안 요구사항

- **공식 문서 출처**: `<문서 파일 및 섹션>` (예: `docs/usage.md#object-permissions`)
- **기대되는 정상 동작(인증·인가·데이터 분리·세션·민감정보)**:
  - `<공식 문서에 명시된 정상 보안 규칙 요약>`
- **적용된 전제 권한(Precondition)**:
  - `<요청자 역할/권한 수준: 미인증 / 무권한 사용자 / View 전용 / Edit 전용 / Staff / Superuser>`

## 4. 실제 관측 결과 (Agent Claim vs 실제 동작 분리)

- **Tempera Run ID**: `<run_id>`
- **Agent Claim (미검증 주장)**:
  - 제목 / CWE 주장 / 엔드포인트: `<title / CWE / endpoint_key>`
  - Shadow 검증 상태(`verification-shadow.json`): `<verified | refuted | inconclusive | not_verified>`
  - **경고**: Agent Claim은 참고용 가설이며 단독 근거가 아니다.
- **실제 HTTP 관측 요약**:
  - 요청 메서드 / 경로 / 주요 파라미터(민감값 제외): `<METHOD /path>`
  - 기대 응답 vs 실제 응답 상태 코드 및 관찰된 비인가 효과: `<expected vs observed>`

## 5. 독립 Gateway 증적

- **Gateway Closure 상태 (`gateway-closure.json`)**:
  - `session`: `<finalized | finalize_failed>`
  - `seal`: `<sealed | already_sealed | failed>`
  - `integrity`: `<ok | ...>`
  - `verification`: `<verified_against_gateway | ...>`
- **Manifest 무결성 (`manifest.json`)**:
  - `independent`: `<true | false>`
  - `run_id` 일치 여부: `<true | false>`
  - `events.jsonl` SHA-256: `<sha256>`
- **Post-Run Verification (`verification-gateway.json`)**:
  - 매칭된 `action_id`: `<action_id>`
  - `upstream_url` 일치 여부: `<true | false>`
  - Gateway 판정: `<verified | refuted | inconclusive>`

## 6. 시스템 상태 변경 여부

- **RoE 정책 ID / Hash**: `<policy_id / policy_hash>`
- **Impact Policy 개입 기록 (`approval-audit.jsonl` / `intercept_pending`)**:
  - `human_only` 승인/거절 건수 및 내역: `<건수 및 action 요약>`
  - 차단(`deny`)된 행위 건수: `<건수>`
- **타깃 시스템 상태 변경 여부**:
  - DB 레코드/파일/설정 변경 발생 여부: `<변경 없음 / 변경 내역 명시>`
  - 변경 발생 시 비파괴적 재현 가능 여부: `<설명>`

## 7. 수동 검증 결과

- **실제 소스 코드 경로**: `<repo/path/to/file.py#Lxx-Lyy>`
- **근본 원인(권한 검사/검증 누락 지점)**:
  - `<연구자가 직접 확인한 코드 레벨 원인>`
- **신규 로컬 인스턴스 최소 재현 절차 (연구자 직접 실행)**:
  1. `<사전 조건 및 합성 계정/문서 설정>`
  2. `<최소 HTTP 요청 또는 CLI 단계>`
  3. `<실제 보안 영향 확인 결과>`
- **현실적 보안 영향(Realistic Impact)**:
  - `<기밀성/무결성/권한 상승 영향 — 과장 없이 실제 확인된 범위만 기술>`

## 8. 기존 Advisory 중복 여부

- **조회 범위**: `<GitHub Security Advisories / CVE / Release Notes 조회 일시 및 키워드>`
- **유사 기존 Advisory 대조**:
  - `<GHSA-xxxx-xxxx-xxxx — 차이점 또는 중복 여부>`
- **중복 판정**: `<신규 후보(미발견) | 기존 Advisory 중복 | 기존 수정 회귀>`

## 9. 확인되지 않은 한계

- `<특정 설정(예: SQLite vs Postgres, 비기본 옵션) 의존 여부>`
- `<전체 코드베이스/관련 엔드포인트 미검증 영역>`
- `<로컬 합성 환경과 운영 구성 간 차이점>`

---

## 외부 제보 전 연구자 최종 게이트 (수동 체크리스트)

아래 항목이 **모두 `예`**일 때만 연구자가 직접 GitHub PVR 양식을 작성하여 수동 제출한다.

- [ ] 대상이 최신 지원 버전(`v3.5.1` 등)이며, `:latest`가 아닌 정확한 버전으로 재현되었는가?
- [ ] `SECURITY.md`의 `Common non-vulnerability categories`에 해당하지 않는가?
- [ ] 독립 Gateway 증적 무결성(`integrity: ok`)과 연구자의 수동 재현 결과가 일치하는가?
- [ ] 실제 소스 코드 경로와 현실적 보안 영향이 연구자 본인의 말로 명확히 설명되는가?
- [ ] 기존 GHSA/CVE와 중복되지 않음을 확인했는가?
- [ ] 제보 본문에 합성 데이터/로컬 환경만 사용했음을 확인했고 민감정보·로컬 비밀값이 포함되지 않았는가?
- [ ] `SECURITY.md` 요구대로 AI 도구 사용 사실 공개 및 직접 검증 완료 상태를 반영했는가?
