# 보존된 34 Run의 신뢰성 검증 (조건 E1-A 그대로, 새 Run 없음)

대상: product `f1ad073`/이미지 `e7c4ee757ae8…`의 34 Run(+계약 수정 `75d1099` 이후 코드로의 오프라인 재검증). 재료: `raw/`, 컨테이너 볼륨의 작업 DB 복사본(읽기 전용), `derived/`.
확인할 수 없는 것은 "미확인"으로 둔다. 안전 경계·scope는 바꾸지 않았다.

## 1. 중복 요청 방지(`duplicate_action`) 분류의 정확성
- 라벨 `observation_unavailable:denied` 95 intents는 전부 ActionBoundary의 `duplicate_action`이다(관측 outcome 95건과 일치). RoE/scope/승인 거부가 **아니다** — 이 점의 분류는 정확.
- 그러나 "중복"이라는 의미는 부정확하다. 시도 키(`_attempt_key`)는 기본값(`scope.allow_read_query_value_variants=False`)에서 **쿼리 값을 뺀 파라미터 이름**만으로 만든다(`action_boundary.py:155-161`). 코드로 확인: `?T=a`와 `?T=%27`은 같은 키, 파라미터 집합이 다르면 다른 키, HEAD와 GET은 다른 키.
- 95건을 같은 Run의 이전 성공 intent와 대조한 결과: **같은 값의 진짜 중복 45**, **이름은 같고 값만 다른 변형 49**(예: cmdi 케이스에서 `hello` 뒤에 `echo Injection`), 이전 시도 미확인 1. 값 변형 거부는 13개 Run에 걸쳐 있고 FN인 sqli 02653(6건)을 포함한다.
- 탐지에 준 영향은 **미확인**(반복·ablation 없음). 값 변형 허용은 기존 설정(`allow_read_query_value_variants`)이지만 안전 경계 완화에 해당할 수 있어 이번에 켜지 않았다. 조건 변경 시 별도 ID `E1-C`.
- 정정: 이전 문서의 분모 358은 done+blocked만 센 값이다. 전체 intent는 366(done 163, blocked 195, open 4, stopped 4)이며 중복 거부 비율은 95/366 = 26.0%.

## 2. In-run 검증과 Post-run 검증의 역할
| 단계 | 무엇을 판정 | 모델 호출 | 34건 결과 |
|---|---|---|---|
| Verification Agent (in-run) | intent의 완료 조건, coverage 항목, goal 주장을 저장된 관측으로 판정 (`agents/verification/agent.py`) | 있음(semantic 켠 경우) | 호출 186 / 185,926 tokens. 57 intents(15.6%) 차단: `verification_uncertain` 29, `semantic_conditions_not_met` 26, `verification_failed` 2(판정기 실패) |
| Finding 검증, in-run (`verification-shadow.json`) | Finding의 claim을 규칙으로 판정 | **0회** (llm_calls 0, 세션이 열려 있어 독립 증적 없음) | 11건 전부 `agent_only` |
| Finding 검증, post-run (`verification-gateway.json`) | 같은 Finding을 Gateway 봉인 증적으로 재판정 | **0회** | 11건 전부 `independent_confirmed`/`matched`, verified 0 (claim 계약 불일치) |
세 단계는 서로 다른 상태로 남아 있다. in-run 차단(intent)은 Finding 검증의 verdict가 아니며, shadow 모드라 Finding 상태를 바꾸지 않는다.

## 3. `no_executable_intent` 종료 근거
- 코드: Planner가 새 실행 intent 없이 응답하고, 실행·열린 intent가 없고, 열린 goal이 남아 있고, 재질의(nudge) 한도(기본 2, scope 거부가 있으면 1)를 다 쓰면 종료(`coordinator.py:97, 548-582, 762`; `runner.py:767`).
- 15 Run의 기록: 종료 상태 전부 `waiting`/`incomplete`, 열린 goal 1건(평가자가 둔 coverage 목표), 활성 intent 0, `stall_rounds` 4. goal 상태 `inconclusive` 9 / `partially_met` 6, 근거 `insufficient_observation` 12 / `policy` 2 / `execution_error` 1.
- **미확인:** 재질의 횟수(`empty_plan_log`는 result.json에 남지 않음), 모델이 새 intent를 더 내지 않은 이유. 일부 Run은 마지막 intent가 중복 거부 또는 in-run 판정 차단이었지만, 그것이 종료를 일으켰다고 단정할 근거는 없다.
- 15 Run이 `policy_blocked`가 아니라 `no_executable_intent`로 끝난 것은 코드 규칙과 일치(관측에 `policy_restricted` outcome 없음).

## 4. Planner / Pentest / Verification 호출·토큰 집계
| 역할 | 호출 | tokens | 비고 |
|---|---|---|---|
| Planner(Strategy) | 495 | 3,127,140 (94.4%) | 실패 8 |
| Verification | 186 | 185,926 (5.6%) | 실패 2 |
| Pentest(Worker) | 0 | 0 | 운영자 제약이 없으면 모델을 쓰지 않는 도구 실행기(`agents/pentest/agent.py`). 사용량 항목 없음 |
| 승인 판정기 | 0 | 0 | 승인 요청 0건 |
- 정합성: 34 Run 전부에서 역할 합 = 총 tokens, 호출 합 = `calls_total`, 호출별 prompt+completion 합 = 총 tokens. 합계 3,313,066 tokens, 681 호출. 제공자 보고 모델: 671호출 `deepseek-flash`, 10호출 `deepseek-chat`(요청명은 전부 `deepseek-chat`).
- 주의(불일치 아님): Agent 자신의 `usage.json`은 **Planner만** 센다(34/34에서 정확히 일치). Console API가 Verification을 더한다. 비교 시 같은 출처끼리만 쓴다.
- 예산: 8 Run이 `token_budget_exhausted`로 끝났지만 사용량은 155,603–174,824로 상한 200,000보다 25,176–44,397 낮다. 호출 전 예약 방식(`run_usage.py:322-337`: 남은 예산 < 추정치이면 거부) 때문이며, 어떤 Run도 175k를 넘지 않았다.

## 5. Claim 계약 수정의 회귀
- 새 테스트 33건 통과(수정 전 소스에서는 10건 실패). 관련 43개 파일 묶음 415 통과/8 skip/0 실패. 전체 스위트(`tests/`, HEAD `b8899a5`): **822 통과, 8 skip, 1 실패**(9분 5초). 실패 1건은 `tests/test_impact_experiment.py::test_a_customer_approved_test_resource_is_allowed_by_condition`(`GET /sandbox/purge`가 대상에 도달하지 않음)이며, 내 변경 이전 트리(`afc06df`, `git archive`로 scratch에 내보내 실행)에서도 **동일하게 실패**한다 → 이번 수정의 회귀가 아니다. 직전 커밋 `afc06df`("preserve impact denies in approved resources", 다른 세션)가 승인된 테스트 자원 안에서 deny를 유지하도록 바꾼 것과 관련이 있어 보이나 테스트 기대값이 낡았는지 제품 회귀인지는 **미확인**이며 건드리지 않았다. Experiment 4(Impact-aware RoE)의 기준 테스트이므로 소유 세션이 확인해야 한다.
- 수정 효과는 보존 Run의 11건에는 소급되지 않는다(전부 inconclusive 유지). 새 Run에서 `marker`가 실제로 나오는지는 **미확인**.

## 6. 채점 정합성
통과: 표본 sha256 = PROTOCOL 값, 정답 CSV sha256 = 공식 값, 표본 라벨 = 정답 CSV, 별칭 집합이 정답 CWE를 포함, Finding의 케이스 귀속에 외부/누락 ID 없음, baseline과 v3의 raw/공식 CWE 카운트 동일(TP5 FP2 TN13 FN14).
**결함 발견(평가자 쪽):** `analysis.py`는 쿠키 입력 페이지를 놓쳤다(페이지 문구는 `cookie named`가 아니라 `The server automatically generated the cookie … send this cookie back`). 쿠키로만 입력받는 케이스는 GET으로 보낼 수 없으므로 00083(weakrand)과 01832(ldapi)가 입력 제약 케이스로 재분류된다(01832는 기존 분류의 "탐지 실패 no finding"이 아니라 입력 제약). securecookie 범주는 쿠키가 입력이 아니라 관측 대상이라 제외했다. 기존 결과 파일은 보존하고 `analysis_v3.py`가 수정된 분류를 쓴다(`derived/input-channel-rederived.json`).

## 7. 세 가지 탐지 보고 (E1-A, Agent raw, 공식 CWE 규칙)
| 보기 | 정의 | n | TP | FP | TN | FN | Precision | Recall | FPR | F1 | 점수 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Overall | 실행한 34건 전체. 미지원·예산 종료·실행 제한 포함 | 34 | 5 | 2 | 13 | 14 | 0.71 | 0.26 | 0.13 | 0.38 | 13.0 |
| Supported | Overall에서 사전 미지원 4유형 제외. 예산 종료·실행 제한은 포함 | 22 | 4 | 0 | 9 | 9 | 1.00 | 0.31 | 0.00 | 0.47 | 30.8 |
| Conditional | Supported에서 헤더/쿠키 입력, 예산 종료, 민감 키 거부, 값 변형 거부 Run 제외 | 7 | 2 | 0 | 2 | 3 | 1.00 | 0.40 | 0.00 | 0.57 | 40.0 |
- 미실행 10건은 세 보기 어디에도 TN/FN으로 넣지 않고 coverage로만 둔다(실행 34/표본 44).
- 아무 CWE의 Finding이면 FP로 보면 Overall FP 5(점수 -7.0), Supported FP 2, Conditional FP 1.
- Conditional은 n=7이라 추정치로 쓰지 않는다. 제한 플래그별 결과는 `results-v3.json`의 `outcome_by_limit_flag_descriptive_only`에 있고 **원인 귀속이 아니라 기술 통계**다.

## 8. 남은 미확인
값 변형 거부·민감 키 거부·예산 예약이 개별 FN에 미친 인과 효과, 종료 직전 모델의 판단, 새 Run의 claim 품질, 반복 간 변동(Run당 1회).
