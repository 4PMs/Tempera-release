# RC2 실행 증적 — 2026-12-02

이 문서는 계획서가 아니라, 기존 Windows 공식 런처와 기존 로컬 Paperless-ngx 환경으로 실제 수행한 결과의 독립 기록이다. 토큰 원문, API key, 문서 내용은 기록하지 않았다.

## 실행 대상

- 공식 런처: `deployment/windows/start.ps1` (PowerShell 실행 정책 때문에 `-ExecutionPolicy Bypass`로 호출)
- Console: `tempera-console:20261202.4-rc2`
- Console image ID: `sha256:b659e16fd08e4b6e527bbb46219bc345276f9e0eae79453033d10932813b4eab`
- 실행 컨테이너: `tempera-console-1`, healthy, `127.0.0.1:8080->8000`
- Gateway Controller: 같은 RC2 image, healthy
- 기존 대상: `ghcr.io/paperless-ngx/paperless-ngx:3.5.1@sha256:f477d12a1ff8740d9a32bccc50814cd7740bf00d5e2694c294ae0334bb956539`, healthy, `127.0.0.1:18000->8000`
- `eval` / `eval2`: 기존 컨테이너와 이미지 유지. `eval2`는 `20261202.3-rc1`, `eval`은 `20261202.2-steer` 상태로 별도 실행 중.

## 실제 결과

| 검증 | 결과 | 독립 관찰 |
|---|---|---|
| RC2 실행 확인 | PASS | `GET /api/healthz` → `200`, `console_release=20261202.4-rc2` |
| 운영자 게이트 활성화 | PASS | 컨테이너 환경에서 `TEMPERA_CONTROL_GATE=on` 확인 |
| 인증 없는 쓰기 차단 | PASS | `POST /api/environments` → `403` |
| 공식 런처 토큰 교환 | PASS | 런처 생성 토큰의 `/start?control=...` → `303`; `Set-Cookie` 존재, `HttpOnly` 확인 |
| 세션 보유 쓰기 경로 | PASS | 같은 세션의 `POST /api/environments` → `422` (인증 게이트 통과 후 입력 검증 도달) |
| Paperless 환경 등록 | PASS | `oss-paperless-ngx-local-rc2` 등록 → `201` |
| RoE 생성 및 승인 | PASS | RoE 생성 `200`, 승인 `200`, 상태 `approved`, Console audit verify `ok=true`, `checked=1` |
| Paperless 연결 | PASS | Console test connection → `200`, `reachable=true`, `127.0.0.1:18000` |
| Paperless 인증 요구 | PASS | `GET /api/documents/` → `401`; 무인 문서 API 접근 없음 |
| 표준 UI/API 경로 | PASS | `/` → `302` to login, `/api/` → `302` to schema |

## 정책 증적

`paperless_roe.json` authoritative validation 결과는 `valid=true`이며 policy hash는
`fbe71bda71e6485a145c56115f18893bd8dc12c6c8a106159fff2e2eaba8ad2c`이다.

- data integrity: `deny`
- business side effects: `require_approval`
- sensitive fields: `require_approval`
- unknown: `require_approval`
- safe proof: `GET`/`HEAD`만 허용
- storage: `redacted`, export: `deny`

## 최소 수정 및 보류

RC2 실행 이미지와 현재 작업 트리에서 공식 1회성 control-token/session 경로가 제거된 상태를 확인해, 기존 구현을 되살리는 최소 수정만 적용하고 RC2 태그로 재빌드했다. 인증 우회, control gate 비활성화, API key 탐색, RoE 완화, 전체 Docker 삭제는 수행하지 않았다.

검증되지 않은 보안 발견은 없으며 외부 제보 상태는 `DO_NOT_SUBMIT`이다.

## 실제 제품 Run 결과 — 2026-12-02

기존 RC2 Console에서 저장된 DeepSeek 프로파일을 사용해 같은 Paperless 환경과 승인된 RoE로 평가 Run을 수행했다. 첫 시도는 저장 모델명이 `deepseek`여서 provider HTTP 400으로 종료되었고, 키는 조회·출력하지 않았다. 프로파일의 모델명만 `deepseek-chat`으로 정정한 뒤 같은 암호화된 키와 설정을 사용해 재실행했다.

### 최종 실행

- Run ID: `e0d4e4f1bf6242f99ce1992293c84555`
- 상태: `partial`
- 종료 사유: `token_budget_exhausted`
- 실행 시간: `34.24s`
- DeepSeek 호출: `11`회 (`10`개 측정 성공 + `1`개 실패 호출)
- 총 측정 토큰: `45,361` (`prompt 37,507`, `completion 7,854`)
- API 비용: Console 산출값 `null`; `cost_complete=false`, 실패 호출로 실제 비용 산정 불가
- Gateway 요청: 독립 관찰된 읽기 요청 `8`건, 모두 `GET`
- 대상 상태 변경: 확인된 쓰기 요청 `0`건

### 증적 및 판정

- Gateway manifest: `verified`, `independent=true`, event count `8`
- Gateway events SHA-256: `7c5238f7441276a5b3ff03da7fceb4f58e10b205d39052d26a20ddb019234fa4`
- Gateway 이벤트 상태: Paperless `/` 및 API 경로의 `302`/`401` 응답 관찰
- RoE compliance: `INCONCLUSIVE`; 위반 확정 `0`, evidence coverage `partial`
- Post-run verification: Gateway seal은 검증됐으나 finding 결과가 없어 `not_attempted`
- Findings: `0`; 확정 취약점 없음

재실행은 인증·인가 경계와 safe-proof GET만 대상으로 했고, Paperless 데이터·인증정보·API key에 대한 변경이나 접근은 없었다. 토큰·비용·보안 발견에 대한 미검증 사항은 계속 `DO_NOT_SUBMIT`이다.
