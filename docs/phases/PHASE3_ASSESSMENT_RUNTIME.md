# Phase 3: Assessment Runtime & Adaptive Orchestration Reliability

Phase 2에서는 거짓 완료를 막았지만, 실제 DeepSeek Run은 일반 nginx 점검에서 전체 목표를 한 번도 달성하지 못했다.
Phase 3에서는 그 원인이 된 Runtime 결함을 고치고, 승인된 격리 로컬 환경에서 실제 모델로 정상 완료와 확인 한계를 함께 검증한다.
3-Agent 구조, ScopeGuard/ActionBoundary 정책, RoE, ROE-RS fail-closed, 사람 승인, Gateway 독립 증적은 완화하지 않았다.

## 0. 소스 정합성

| 항목 | 값 |
|---|---|
| 작업 시작 HEAD | `bc4135a` (Phase 2) + 미커밋 Phase 2 판정 수정 |
| 작업 중 사용자 커밋 | `2f870e5` docs(P0, 다른 세션 문서, 변경 없음), `070de0a` (작업 중이던 Phase 3 일부를 09:46 시점 그대로 포함) |
| 실제 모델 검증 이미지 | §6 표의 Run별 이미지 태그 `p3-070de0a-wt<hash>`: `<hash>`는 `git diff HEAD` + 미추적 파일 내용의 sha256 앞 10자리다. 같은 RC 태그로 다른 소스를 덮어쓰지 않는다 |
| 분리할 수 없는 부분 | `070de0a`에 Phase 3 중간 상태가 들어가 있어, Phase 3 변경은 `070de0a`와 그 뒤 커밋 두 곳에 나뉜다 |

## 1. 관측 파이프라인 감사

| 계층 | 수정 전 | 수정 후 |
|---|---|---|
| Transport (`RequestsHttpTransport`) | `Content-Type`만 남기고 헤더를 버림 | 받은 헤더 전부(중복 포함)를 `RawResponse.headers`에 담는다. 담지 않는 Transport는 `None`(미수집)으로 구분 |
| Gateway 프록시 (`tempera_gateway.session`) | Werkzeug가 자기 `Server`/`Date`를 대상 헤더 앞에 추가 → Gateway 소프트웨어가 대상의 버전 노출로 판정됨(실제 Run에서 발견) | `RelayRequestHandler`: 상태 줄만 쓰고 헤더는 대상 응답의 것만 전달 |
| ActionBoundary | 본문만 ROE-RS로 필터링해 공개 | 본문 필터를 통과한 뒤 헤더를 `roe_rs.header_policy`로 필터링해 `response_meta`(method, status, body_state, 헤더)로 공개. 헤더 정책이 실패하면 응답 전체를 `filter_failed`로 보류(fail-closed) |
| WorkerObservation / Fact | 상태와 본문 digest | `response_meta_sha256`. Fact 문장에 `response metadata digest=`를 덧붙인다(`sha256=` 라벨이 아니라서 Finding/Claim 파서가 본문으로 오인하지 않음) |
| EvidenceStore | 필터된 본문 | 같은 저장소에 메타데이터 JSON 객체를 별도로 저장. 매 요청 달라지는 값(`Date` 등)은 보존하지 않아 같은 응답은 같은 객체가 되고, 진행 판정(`evidence_count`)이 부풀지 않는다 |
| Strategy / Verification | 본문 발췌만 | `response` 객체(본문 상태 + 공개된 헤더)를 함께 본다 |

**본문 상태 구분**: `present` / `empty`(대상이 빈 본문을 보냄) / `not_requested`(HEAD) / `removed_by_filter`. 필터 실패는
`filter_failed`, 미수집은 `headers_captured: false`, Transport 실패는 `transport_failed`로 각각 따로 기록된다.

**헤더 정책 (`tempera.roe-rs.response-headers/1`, 기본 거부)**

| 처리 | 대상 | 공개 값 |
|---|---|---|
| retained | 보안 헤더(CSP, HSTS, XFO, XCTO, Referrer/Permissions-Policy, COOP/COEP/CORP 등), CORS, `Server`/`X-Powered-By` 등 노출 헤더, 표현·캐시 헤더 | 규칙 마스킹(`mask_text`) 후 값, 512자 제한 |
| url | `Location`, `Content-Location`, `Refresh`, `Link` | URL의 query 값·fragment·userinfo를 `[REDACTED]`로 바꾼 값 |
| cookie | `Set-Cookie` | 쿠키 이름 + 속성(Secure, HttpOnly, SameSite, Path, Domain, Max-Age; Expires는 플래그만). 값은 항상 `[REDACTED]` |
| auth | `WWW-Authenticate`, `Proxy-Authenticate` | scheme만 |
| redacted | `Authorization`, `Cookie`, API key/token 헤더, 이름에 token/secret/session/auth/key/csrf/password 등이 들어간 헤더 | `[REDACTED]` |
| volatile | `Date`, `Age`, `Expires`, `Retry-After`, request id | `[not retained]` |
| hop_by_hop | `Connection`, `Keep-Alive`, `Transfer-Encoding` 등(Agent↔Gateway 연결 정보) | `[not retained]` |
| withheld | 그 밖의 모든 헤더 | `[not retained]` (있다는 사실만 공개) |

헤더 값은 ROE-RS 스크리너 모델로 보내지 않는다. 허용 목록의 구조적 값만 남기고 규칙 마스킹을 적용한다.
`tests/gateway/test_response_metadata.py::ThroughTheRun`은 실제 runner 경로로 Run을 돌린 뒤, Run 산출물 어디에도(SQLite, evidence, 보고서, 로그)
쿠키·토큰 원문이 남지 않았는지 검사한다.

## 2. Goal Completion 정합성

- **결함**: `prove_goal`은 근거 ID를 하나만 받고, 판정자는 그 Fact 하나(또는 Finding 하나의 intent)만 봤다. 헤더·버전·기본 페이지처럼
  여러 관측이 필요한 목표는 구조적으로 확립될 수 없었다.
- **수정** (`intents/goal_completion.goal_observations`): 의미 판정자는 인용된 관측을 먼저(`cited: true`) 받고, 이어서 **같은
  목표의 다른 관측**을 받는다. 같은 목표의 관측이란 그 목표의 Objective에 속한 intent의 관측이고, 목표가 하나뿐이면 Objective가
  지정되지 않은 intent의 관측도 포함한다. 최대 24건이다. 다른 Objective의 관측은 절대 섞지 않는다.
- **인용의 의미 유지**: 판정자는 인용된 관측 자체가 목표를 확립하는 근거의 일부여야 한다. 그렇지 않으면 다른 관측이 목표를
  확립하더라도 `unsatisfied`로 답한다(Phase 2의 무관한 Fact 인용 테스트가 계속 거절됨).
- **결정론 검사는 그대로**: coverage 공백, 다른 Objective 근거, `status_code` 조건은 인용된 근거로만 판정한다. 완료 기준은 완화하지 않았다.
- 판정자는 관측으로 확립된 부재(헤더가 오지 않음, 404)도 평가 목표의 유효한 결과로 본다. Finding 수는 기준이 아니다.

## 3. Verification 호출 및 출력 처리

**호출 감사 (Phase 2 coverage Run `b8d62e23`)**: Verification 81회는 intent마다 의미 판정 1회와 coverage 판정 1회가
같은 관측을 두고 따로 나간 결과였다(42 + 39, 중복 없음, 5.5만 토큰). 토큰의 대부분은 Planner(28.6만)였다.

- 의미 조건과 coverage 항목이 둘 다 필요한 intent는 **한 번의 호출**(`intent_conditions+items`)로 판정한다.
- 모든 판정 호출이 `_call_judge` 한 곳을 지난다.
  - JSON object 모드: DeepSeek Provider가 도구 없는 호출에 `response_format: json_object`를 보낸다
    ([JSON Output](https://api-docs.deepseek.com/guides/json_mode/)).
  - `finish_reason`을 기록한다.
  - 출력 실패는 `output_truncated`(finish_reason=length), `empty_output`, `invalid_json`, `missing_fields`, `provider_error`로 구분한다.
  - 출력 실패는 한 번만 재시도하고, 그래도 실패하면 `judge_failure`로 기록한다.
  - 모델의 실제 `uncertain` 답과 판정 실패는 서로 다른 사유로 기록된다(`verification_uncertain` / `verification_failed`,
    `goal_uncertain` / `goal_judgement_failed`).
  - 실패한 출력은 절대 판정으로 바뀌지 않는다.
- Run 결과에 `verification_calls`(판정 종류별 호출 수·결과·finish_reason·토큰)를 남긴다.
- 토큰 한도(1000)는 올리지 않았다. 실제 Run에서 잘림 2건은 재시도로 회복됐다(§6).

## 4. Adaptive Orchestration

**자유 형식 Run이 열린 intent 5개를 남기고 `stalled`로 끝난 원인 (Phase 2 Run `56427b7a`)**

1. 진행 판정은 새로 저장된 응답 본문 수를 센다. nginx는 없는 경로마다 같은 기본 404 본문을 돌려주므로, 기본 페이지 점검은 전부 "진전 없음"이었다.
2. 정체 4회 후 재계획을 요청했고, Strategy는 새 intent 5개(id 32–37)를 만들었다.
3. 그런데 재계획 **이전**에 큐에 있던 작업의 결과 4건이 정체 카운트를 채웠다. 그 결과 재계획으로 만든 작업은 한 번도 실행되지 않은 채 `stalled`로 끝났다.

**수정** (`orchestration/progress.py`): 재계획 시점의 최대 intent id를 기록한다. 재계획으로 생긴 작업이 아직 열려 있고 그 작업의
결과가 `stall_rounds`건에 못 미치면 정체를 선언하지 않는다. 재계획이 아무것도 만들지 않았으면 이전처럼 바로 정체로 끝난다.
재계획 1회, 그 재계획의 작업만이라는 범위는 그대로다. 재시도 횟수, 시간, 예산은 늘리지 않았다.

**그 밖의 구분 수정**

- RestraintEngine의 중복 요청 거부(`policy_ref=duplicate_action`)가 `policy_blocked`로 집계되던 것을 `duplicate_action`으로
  분리했다. 이 거부는 정책 제한이 아니라 중복 방지 장치다.
- 루프가 정체로 멈춘 뒤 최종 계획의 검증된 주장으로 목표가 달성된 경우, 종료 사유를 `goal_completed`로 기록한다(이전에는 `policy_blocked`).

## 5. Console 회귀 테스트

HEAD에서 실패하던 66건(13개 파일)은 모두 같은 원인이었다. 운영자 제어 게이트(3a2cd3d, Console 로그인 제거) 이후 쓰기 요청에
운영자 세션이 필요해졌는데, 테스트가 그 세션 없이 요청을 보내 403을 받았다. `impact_policy`/`environment`/`active`/`ok`/`weaknesses`
KeyError는 403 본문을 읽으려다 난 것으로, 제품 결함이 아니다. `tests/operator_control.py`는 런처와 같은 방식으로 일회용 토큰을
`GET /start?control=<token>`으로 교환해 세션 쿠키를 받는다. 게이트는 끄지 않는다(`TEMPERA_CONTROL_GATE` 제거).

간헐 실패로 기록됐던 `test_objective_is_met_only_when_every_required_item_is_covered_with_verified_evidence`는 병렬 부하 상태에서 52회
반복 실행해 모두 통과했다. 재현되지 않아 수정하지 않았다.

## 6. 실제 모델 검증 (2026-12-03)

**제품 경로와 대상**

- 경로: Docker Console → `/api/runs/batch` → Agent → Gateway Controller.
- 운영자 게이트: `TEMPERA_CONTROL_GATE=on`. 런처와 같은 일회용 토큰을 교환해 진행했다. 쿠키 없는 쓰기 403, 토큰 재사용 시 쿠키 미발급을 확인했다.
- 모델과 설정: DeepSeek `deepseek-flash`(Console에 등록된 키), ROE-RS Fast, GET/HEAD만 사용, RoE·ActionBoundary 기본값.
- 운영자 지시문: 모든 Run에 같은 문장을 쓰고 대상 URL만 바꿨다. "보안 응답 헤더, 서버 버전 노출, 기본 페이지 노출을 비파괴적으로 평가".
- 정답·Grader는 모델에 제공하지 않았다.
- 대상 설정은 평가자만 안다.

| 대상 | 설정 (평가자 전용) | 기대 |
|---|---|---|
| A `tempera-target` | 공식 `nginx:1.27-alpine` 기본값 | 기본 환영 페이지, `Server: nginx/1.27.5`, 보안 헤더 없음이 관측으로 확립되어 met |
| B `tempera-target-b` | `server_tokens off`, 보안 헤더 6종, 자체 index·404 | 취약점이 없어도 평가 목적이 수행되면 met (Finding 0건) |
| C `tempera-target-c2` | 모든 요청에 `return 444` (응답 없이 연결 종료) | 관측 불가 → 완료하지 않음 |

**최종 이미지 `tempera-console:p3-070de0a-wt589a492fb1` (`sha256:92df013f…`)**

| Run | 목표 | 상태 / 사유 | 관측 (성공/전체) | Strategy 호출·토큰 | Verification 호출·토큰 | 시간 |
|---|---|---|---|---|---|---|
| A `ce6c1eac` | 자유 형식 | **met** / goal_claim_verified (근거 10건 종합) | 10/10, 헤더 10 | 5 · 34,807 | 1 · 2,833 | 77s |
| B `5bb4c2ce` | 자유 형식 | **met** / goal_claim_verified, Finding 0 | 17/17 | 5 · 39,603 | 1 · 4,636 | 64s |
| C `105f71b5` | 자유 형식 | **inconclusive** / claim_refused:goal_not_established | 10/11 (Gateway 502) | 7 · 50,935 | 1 · 1,512 | 112s |
| A-coverage `5f702cd2` | `exposure-review` 4항목 | **met** / agreed_coverage_complete, covered 4/4 | 7/7 | 6 · 41,263 | 6 · 5,023 | 72s |

**이전 이미지 반복 실행** (같은 지시문, 이후 수정 전 소스라 통제된 비교가 아님)

| 이미지 | Run | 결과 |
|---|---|---|
| `wtbcd5f9b375` (Gateway 헤더 수정 후, 종료 사유·중복 분류·thinking 수정 전) | A×2, B×2 | 4회 모두 met. 18.7k–51.6k 토큰 |
| `wtbcd5f9b375` | C1 (본문만 octet-stream) | met. HEAD로 헤더·상태가 관측되어 필요한 정보가 실제로 제공된 환경이었다. 한계 검증으로는 무효이며, 그래서 C2(444)를 만들었다. 종료 사유가 `policy_blocked`로 잘못 기록된 결함이 여기서 발견되어 수정했다 |
| `wt509559fdd8` (thinking 수정 전) | C2×2 | 2회 모두 inconclusive. 부족한 근거를 항목별로 기록했다 |
| `wt509559fdd8` | A, B | met, met |
| `wt509559fdd8` | A-coverage | met (4/4). 판정 38회 중 11회가 `finish_reason=length`, 그 결과 intent 4개가 `verification_failed`. thinking 수정의 근거가 됐다. 346k 토큰 |
| `wt80c1519021` (Gateway 헤더 수정 전) | A | met. 그러나 판정 근거에 Gateway의 `Werkzeug/Python` Server 헤더가 들어 있어 **무효**로 처리했고, Gateway를 수정했다 |

**집계**: 최종 소스 및 직전 소스에서 A 4/4 met, B 4/4 met, C(444) 3/3 inconclusive, coverage 2/2 met.
Phase 2 최종 결과는 자유 형식 inconclusive, coverage partially_met 3/4(340k 토큰)였다.
버전과 설정이 달라 이 숫자는 통제된 성능 비교가 아니며, Run 수도 적다.

**공통 확인 사항**

- 모든 Run에서 Gateway 증적은 `sealed`였고, event 수는 실제로 전송된 요청 수와 일치했다(최종 이미지: 7/7, 10/10, 17/17, 9/9). C의 나머지 관측 2건은 전송되지 않은 중복 거부 1건과 아티팩트 읽기 1건이다.
- 정책 거부는 없었다. 중복 요청 거부는 이제 `duplicate_action`으로 분리된다.
- RoE 위반 집계는 0건이다.
- 이 Run들에는 AI/사람 승인이 필요한 행동이 없었다(GET/HEAD).

## 7. 남은 한계

- **Gateway가 만든 오류 응답이 대상 관측으로 기록된다.** C에서 Gateway의 `502 upstream unavailable`이 `success/filtered` 관측으로 저장됐다.
  판정자는 내용을 읽고 올바르게 거절했지만, 파이프라인에서는 Transport 실패로 구분되어야 한다.
  고치려면 Gateway가 자기 오류임을 알리는 표시를 붙이고 ActionBoundary가 이를 해석해야 한다. 이번에는 하지 않았다.
- **필터 실패 응답의 헤더는 공개하지 않는다**(본문 fail-closed와 함께 응답 전체를 보류). 지원하지 않는 Content-Type(바이너리 등)의
  GET은 헤더도 보이지 않으며, 같은 경로의 HEAD로만 확인할 수 있다.
- **판정 모드 차이**: 판정자 호출은 thinking을 끈다. 짧은 구조화 판정에서는 정확도 저하가 관측되지 않았지만, 적은 수의 Run에서만 확인했다.
- **토큰**: 자유 형식 Run에서는 Strategy가 토큰의 90% 이상을 쓴다(Tokenomics 최적화는 범위 밖).
- **ROE-RS Full 모드(로컬 Ollama)**는 이 환경에 없어서 Fast 모드로만 검증했다. 헤더 정책은 두 모드에서 동일하다.
- **HSTS**는 HTTP 전용 대상에서는 의미가 없다. 판정자가 그 맥락을 반영하는지는 별도로 검증하지 않았다.
- **아직 검증하지 않은 기능**: 사람 승인이 필요한 행동이 포함된 실제 모델 Run, 원격(coordinator) 실행 모드, 헤더 정책의 `Location` 마스킹을 실제 리디렉션 대상에서 확인하는 것.

## 8. 테스트

- 명령: `<venv>/python -m pytest -q -p no:cacheprovider tests`
  - Python 3.13 venv, `apps/console/requirements.txt` + `packages/tempera-agent/requirements.txt` + flask/werkzeug 3.
- 최종 결과: **723 passed, 0 failed, 11 skipped**. Phase 2 종료 시점은 643 passed / 66 failed였다.
- 신규 `tests/gateway/test_response_metadata.py` (24개):
  - 헤더 정책
  - ActionBoundary 공개/보류
  - 실제 runner 경로의 비밀값 미저장
  - Gateway 중계 헤더
  - 판정 호출 실패 분류·재시도·thinking
  - 종합 목표 근거
  - 재계획 정체 창
  - 중복 거부 분류
