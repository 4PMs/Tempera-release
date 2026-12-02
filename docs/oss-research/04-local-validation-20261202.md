# Paperless-ngx 로컬 연구 환경 검증 결과

상태: `CONNECTION_VALIDATED_RUN_PENDING`

후보 상태: `DO_NOT_SUBMIT`

검증 일시: 2026-12-02 KST

## 대상 및 로컬 환경

- 제품: `paperless-ngx/paperless-ngx`
- 실행 버전: `v3.5.1`
- 공식 최신 릴리스 확인: `v3.5.1` (2026-11-18)
- 실행 이미지: `ghcr.io/paperless-ngx/paperless-ngx:3.5.1`
- 플랫폼 이미지 digest: `sha256:f477d12a1ff8740d9a32bccc50814cd7740bf00d5e2694c294ae0334bb956539`
- Compose 프로젝트: `tempera-oss-paperless`
- 대상 주소: `http://127.0.0.1:18000`
- 저장소: SQLite + Valkey, named volumes `paperless_data`, `paperless_media`, `paperless_redis`
- 외부 메일, OIDC, webhook, AI 연동: compose에서 구성하지 않음

독립 확인:

- `docker compose -f scripts/oss-research/compose.paperless.yaml config` 성공
- Paperless webserver 및 broker 기동, webserver healthcheck `healthy`
- `GET /api/` 로컬 응답 `200`
- 컨테이너 로그의 Paperless 버전 `v3.5.1`
- `docker buildx imagetools inspect`의 linux/amd64 manifest digest가 compose digest와 일치
- Console `GET /api/healthz`: `status=ok`, `execution_mode=local`
- Gateway Controller `/api/status`: `ready=true`, observer 및 evidence 구성 정상

## 합성 데이터 및 권한

기동 전 DB 상태는 사용자 7명, 문서 3개였다. 검증 중 다음만 추가했다.

- 합성 일반 사용자 `tempera_researcher`: active, non-staff, non-superuser
- 합성 문서 `tempera-synthetic`: 소비 디렉터리 처리 후 생성

기동 후 DB 상태: 사용자 8명, 문서 4개.

Paperless 공식 문서에 따르면 superuser는 모든 객체에 접근하므로 일상 사용에는 일반 계정을 권장하고, 소비 디렉터리 문서는 기본적으로 owner/추가 권한이 없으며 workflow로 조정할 수 있다. 이번 결과의 합성 문서가 owner 없이 생성된 것은 이 정상 동작과 일치한다.

## 공식 요구사항 기준 관측

기준 문서:

- `SECURITY.md`: 버전, 필요한 설정/권한, 재현 단계, 영향, 증적, 안전하지 않은 선택 설정 의존 여부를 제보에 포함
- Usage: 전역 권한과 object-level 권한, owner/view/edit, superuser 및 workflow 권한
- Configuration: 세션 만료/정리, MFA 관련 설정, `/api/token/` rate limit

실제 관측:

- loopback-only 포트 바인딩과 허용 host/CSRF origin이 compose에 고정됨
- 일반 사용자와 superuser가 분리된 기존 합성 계정 구조가 존재함
- `disabled_user`는 비활성 상태로 저장됨
- source/owner 없는 소비 문서가 생성됨
- 초기 상태를 지우거나 복원하는 작업은 수행하지 않음
- 실행 중 프로세스에서 Ollama 컨테이너/실행은 확인되지 않음

이 항목들은 정상 동작 관측이며 취약점 주장이 아니다.

## Tempera 연결 및 차단 지점

확인된 것:

- 기존 `compose.yaml` 경로의 Console/Gateway Controller가 모두 healthy
- Console은 `local` execution mode로 응답
- Gateway Controller는 독립 observer/evidence 구성과 readiness를 보고
- 기존 `paperless_roe.json`은 Tempera RoE contract validation을 통과함
- policy hash: `fbe71bda71e6485a145c56115f18893bd8dc12c6c8a106159fff2e2eaba8ad2c`
- ActionBoundary 정책은 data integrity `deny`, business side effect/sensitive data/unknown `require_approval`, safe proof는 GET/HEAD로 유지됨

차단된 것:

- 현재 Console 컨테이너가 시작 시 `TEMPERA_CONTROL_TOKEN` 없이 기동됨
- `/api/environments` 및 `/api/roe` 등록은 Console의 fail-closed control gate 때문에 `403` 반환
- control gate를 끄거나 다른 세션/컨테이너를 재기동하지 않았음
- 따라서 이번 검증에는 Tempera가 Paperless에 실제 Run을 수행한 Agent Claim, Gateway sealed evidence, post-run verification이 없음
- DeepSeek Run 및 ROE-RS Full Mode 실행 결과도 없음. Ollama는 실행하지 않음.

이것은 대상 제품의 보안 관측이 아니라 연구 harness의 연결 미완료 상태다.

## 결과 분류

| 항목 | 상태 |
|---|---|
| 제품 기동/healthcheck | 확인됨 |
| 버전/digest 고정 | 확인됨 |
| 합성 사용자/문서 | 확인됨 |
| 공식 권한 모델과 정상 관측 일치 | 부분 확인됨 |
| Tempera Console/Gateway health | 확인됨 |
| Tempera target registration | 차단됨 (`403`, control token 없음) |
| Agent Claim | 없음 |
| Gateway Evidence | 없음 |
| Verification | 없음 |
| 신규 취약점 | 확인되지 않음 |
| Advisory 중복 검토 | 후보 finding 없음으로 미수행 |
| 제출 가능 여부 | `DO_NOT_SUBMIT` |

## 수동 검증 및 한계

연구자가 다음을 별도 수행해야 실제 보안 연구 결과가 된다.

1. 다른 세션을 건드리지 않는 새 Console 기동에서 기존 operator control flow로 control cookie를 확보한다.
2. 해당 세션에서만 loopback 환경과 승인된 RoE를 등록한다.
3. DeepSeek 기존 평가 설정과 ROE-RS Full Mode 의존성을 확인한 뒤, 읽기 전용 safe-proof Run만 실행한다.
4. Agent Claim, Gateway sealed evidence, post-run verification을 각각 확인한다.
5. 실제 신규 현상이 있을 때만 코드 경로, 최소 재현, 영향 및 기존 advisory 중복을 사람이 검토한다.

현재 증적만으로는 취약점, advisory 중복 여부, 세션/MFA/API token의 end-to-end 동작을 확정할 수 없다.

## 잔여 연결 검증 결과

기존 Paperless 환경과 기존 Tempera 세션을 변경하지 않고, `tempera-oss-eval2`라는 별도 Compose 프로젝트를 사용했다. 별도 Console은 `127.0.0.1:18082`에 바인딩했고 별도 named volumes를 사용했다.

- Operator Control: 정상적인 일회성 token redeem 성공
- 환경 등록: `oss-paperless-ngx-local-eval2` 생성
- RoE: `approved`, policy hash `4b585e08b893088ffc5047ebcba12186be45dbd13792dd76f8b599f51c5473d4`
- Console 연결 테스트: HTTP `200`, `reachable=true`, 대상 `127.0.0.1:18000`
- 등록 endpoint discovery: HTTP `200`, `HEAD` 결과 `HTTP 302`
- Gateway Controller: healthy, observer 구성 및 readiness 확인

연결 discovery가 Console Run 기록으로 저장되었다.

- Run ID: `4a12e659-4a6e-43bf-8291-0a34d13283d1`
- 상태: `completed`
- 종료 사유: `HTTP 302`
- `roe_rs_masking_mode`: `full`
- 모델/provider: 없음 (`model=null`, `provider=null`)
- 토큰 사용: `0`
- 위반: `0`
- ROE compliance: `NOT_EVALUATED` (실행 action이 없어 평가 clause 0)

이 결과는 정상 인증과 제품 endpoint 연결 및 Full Mode 설정 수용을 증명하지만, discovery는 DeepSeek assessment Run이 아니다. 따라서 다음은 아직 생성되지 않았다.

- DeepSeek 실제 Run
- ActionBoundary를 통과한 Agent action
- 대상 요청에 대한 Gateway 독립 sealed event
- post-run Gateway verification
- finding 또는 제출 가능한 보안 결과

해당 Run의 Gateway endpoint는 `integrity=unknown`, `available_files=[]`이고 finding verification은 `counts_as_confirmed=false`이다. 따라서 이 Run을 독립 Gateway 증적이나 보안 finding으로 해석하지 않는다.

## DeepSeek 실행 확인

기존 `tempera-oss-eval2`만 재사용해 설정의 존재 여부를 값 노출 없이 확인했다.

- `DEEPSEEK_API_KEY`: 별도 eval2 Console 환경변수에서 `empty`
- `OLLAMA_API_KEY`: `empty`; Ollama 실행/호출 없음
- eval2에 저장된 실제 DeepSeek provider profile은 탐색하지 않음
- 다른 세션의 API Key, 암호화 volume, provider 설정은 읽거나 복제하지 않음
- 따라서 실제 DeepSeek 호출, 모델 Usage, Full Runtime action, ActionBoundary 판정, Gateway target-event 봉인은 수행하지 않음

차단 사유: 운영자가 eval2에 등록한 DeepSeek 설정/API Key가 확인되지 않음. 이 항목은 추가 탐색 없이 `BLOCKED_CONFIGURATION`으로 기록한다.

## 종합 판정

현재 확인 가능한 결과는 Paperless 정상 기동, 합성 데이터 보존, loopback 연결, Operator 인증, 승인 RoE 전달, Full Mode 설정 수용 및 discovery Run 저장이다. 보안 취약점이나 보안 영향은 관측되지 않았으며, 모든 미확인 결과는 `DO_NOT_SUBMIT`이다.

## 책임 있는 제보

실제 신규 취약점이 확인될 때만 Paperless-ngx `SECURITY.md`가 안내하는 GitHub Security Advisory 경로를 사용한다. AI 활용 사실을 명시하고, 자동 신고하지 않는다.

## 2026-12-02 실제 평가 Run 결과 보강

이 절은 초기 연결 기록을 대체하지 않고, 현재 `tempera-oss-eval2`에서 실제로 수행한 평가 시도를 추가로 기록한다.

- 로컬 단일 사용자 설치: `TEMPERA_CONTROL_GATE=off`로 동작. loopback 로컬 설치에서 Console 로그인 없이 사용할 수 있으며, 공유 배포는 별도 명시적으로 gate를 켜야 한다. 기존 Human-only 승인, RoE, ActionBoundary는 변경하지 않았다.
- 저장된 provider: `provider=deepseek`, `model=deepseek`, `has_key=true`. API key 값은 읽거나 보고서에 기록하지 않았다.
- 대상: `http://127.0.0.1:18000`, Paperless-ngx `v3.5.1`, image digest `sha256:f477d12a1ff8740d9a32bccc50814cd7740bf00d5e2694c294ae0334bb956539`.
- RoE: approved RoE `id=1`, Full masking, Human-only approval, existing ActionBoundary 적용.
- Ollama: 실행하지 않음.

실제 Run 기록:

| Run ID | 결과 | 관측된 원인 | Usage / 비용 | 판정 |
|---|---|---|---|---|
| `9df71a9d2080445da09d6438d336565d` | `partial`, step 1 | provider 호출 전 run token budget 사전 차단 (`4000`) | provider 호출 없음, tokens/cost 없음 | 평가 불가 |
| `7096d50294ef443881651acbdb1a25e3` | `partial`, step 1 | provider 호출 전 run token budget 사전 차단 (`16000`) | provider 호출 없음, tokens/cost 없음 | 평가 불가 |
| `9e3ec9bfe1534629bf835866ceb217be` | `partial`, step 1 | 실제 planner provider 요청이 HTTP `400`으로 거부됨 | failed call 1, latency 약 `214 ms`, tokens/cost 미수집 | 평가 불가 |

마지막 Run은 실제 DeepSeek provider 경로까지 도달했지만 응답 본문이 보존되지 않아 HTTP 400의 세부 원인은 확정하지 않는다. 저장된 모델 문자열 `deepseek`는 로컬 Console catalog의 `deepseek-chat` 및 agent 기본값 `deepseek-flash`와 다르므로, 연구자가 operator UI에서 모델명을 확인해야 한다. 이 기록만으로 키 오류나 제품 취약점으로 단정하지 않는다.

Gateway 독립 증적:

- 마지막 Run의 Gateway manifest는 sealed 상태이며 event count는 `1`이다.
- target event는 Paperless loopback endpoint에 대한 GET, upstream status `302`로 기록됐다.
- post-run independent evidence verification은 `matched=1/1`, `independent_evidence=true`, findings 없음으로 확인됐다.
- Run이 partial이고 모델 응답/검증 source가 없으므로 RoE compliance와 보안 finding 검증은 `INCONCLUSIVE`이며 `counts_as_confirmed=false`이다.

결론:

- Paperless 정상 기동, 합성 데이터 보존, 등록된 DeepSeek profile 존재, Full Mode 설정 전달, Gateway 증적 봉인은 관측됐다.
- DeepSeek 기반 Full Mode 제품 평가의 실제 완료, Usage/cost/coverage 산출, Agent Claim과 독립 Verification의 보안 결과 확정은 HTTP 400으로 차단됐다.
- 신규 취약점은 확인되지 않았다. 추가 반복 실행이나 인증 우회 없이 상태를 `DO_NOT_SUBMIT`으로 유지한다.
- 최소 수동 조치: operator가 저장된 DeepSeek 모델명을 실제 지원 모델과 대조하고, 필요하면 Console의 기존 provider 편집 기능으로 모델 필드만 수정한 뒤 한 번의 재실행을 승인한다. API key, 볼륨, 다른 세션의 토큰은 조사하거나 변경하지 않는다.
