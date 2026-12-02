# Phase 2: Goal Completion & Assessment Reliability

Phase 1([PHASE1_GOAL_MANAGEMENT.md](PHASE1_GOAL_MANAGEMENT.md), 커밋 `6299d5b`의 파이프라인 수정)은 목표 상태를
추가했지만, `prove_goal`은 인용한 Fact/Finding ID가 실제로 있는지만 확인했다. Phase 2는 **완료 주장과 최종 판정을
분리**하고, 끝난 Run의 목표 상태가 실제로 결론으로 기록되도록 한다. 3-Agent 구조, ScopeGuard/ActionBoundary/RoE,
ROE-RS fail-closed, 사람 승인, Gateway 증적 구조는 변경하지 않았다.

## 1. 감사 결과 (수정 전 코드 기준)

| 질문 | 수정 전 | 근거 |
|---|---|---|
| 1. 자유 형식 목표 해석 | objectives가 없는 Console Run은 Goal 노드 텍스트가 운영자 문장이 아니라 Console이 덧붙인 지시문 전체("모든 약점을 report_finding으로 기록해야 달성")였다 | `local_orchestrator._assessment_goal` → `goal.description` → `TaskStore.bootstrap` fallback |
| 2. Acceptance Criteria가 없는 목표 | 모델의 `prove_goal` 하나로 met | `_mark_goal_met`은 coverage 공백과 증거 소속만 확인 |
| 3. Goal/Objective 분리 | 저장은 분리(goal 노드 + `objectives`), 판정은 미분리(Objective의 `completion_conditions`를 증명 시 확인하지 않음) | `objective_ledger`, `_mark_goal_met` |
| 4. `prove_goal` → met 검사 | open goal, confirmed Fact/Finding, coverage 공백 없음 | `planner._proof_tool_calls`, `_mark_goal_met` |
| 5. 무관한 Fact 인용 | **성공 처리됨** | 관련성 검사 없음 |
| 6. 미검증 Finding으로 완료 | **가능**. Finding은 저장 즉시 `confirmed`이고 Shadow 판정은 상태를 바꾸지 않음 | `finding_records.status`, `record_shadow` |
| 7. 관측 보존 + 선행 조건 보호 | 보존함. 거절된 intent는 `blocked`로 남아 후속 intent가 실행되지 않음 | `coordinator.settle`, `claim_next` |
| 8. 종료 사유와 목표 상태 일관성 | **불일치**. `no_executable_intent`/`stalled`/`step_limit`로 끝난 Run은 task가 terminal이 아니어서 목표가 `in_progress`/`pending`으로 저장됨. 목표 일부 포기로 끝난 Run은 `no_executable_intent`로 기록됨. Console 뷰는 끝난 Run의 상태를 SQLite에서 다시 계산해 덮어씀 | `TaskStore.show`, `runner.termination_reason`, `orchestration_view` |

그 외 Runtime 결함: Finding만 기록하고 새 intent가 없는 계획 뒤에는 Planner가 다시 호출되지 않아 Run이 즉시
종료됐다. ActionBoundary 거부는 intent 사유가 `observation_unavailable`로 기록돼 정책 제한을 구분할 수 없었다.

## 2. Goal Completion Runtime 흐름 (수정 후)

```
Strategy prove_goal(goal_id, evidence_id)          ← 완료 "주장"
  → Coordinator._verified_proofs                   ← 주장마다 판정, 결과는 goal 노드의 verification_reports에 저장
      → VerificationAgent.verify_goal_claim
          1) intents/goal_completion.judge_goal_claim (결정론, 모델 호출 없음)
             - goal이 open인가
             - Finding 인용 → 그 Finding을 낳은 intent의 관측 Fact로 대체 (Finding 문장은 해석이지 증거가 아님)
             - Objective coverage 공백 → refused(coverage_gaps)
             - 다른 Objective의 관측 → refused(evidence_from_another_objective)
             - status_code 계열 Acceptance Criteria 불충족 → refused(completion_conditions_not_met)
             - 합의 coverage 전부 credited + 자유문 조건 없음 → verified(agreed_coverage_complete)
             - 나머지 → needs_semantic (목표 원문/자유문 조건 해석 필요)
          2) 의미 판정 (needs_semantic일 때만, 주장당 1회, 근거별 캐시)
             - 입력: 고객 목표 원문, 합의 조건, 인용 관측의 URL·상태·ROE-RS 필터 발췌
             - Planner의 주장 이유는 입력하지 않음
             - satisfied → verified / unsatisfied → refused / uncertain·오류·모델 없음 → unverified
  → verified만 TaskStore.apply_plan/apply_final_plan으로 전달 → goal met
  → 거절·미검증은 Planner 컨텍스트(goal_claim_feedback)로 돌아가고, 빈 계획 재요청 경로로 재계획 기회를 받음
```

모델 없는 HTTP 상태 확인 모드(`expected_http_status`)는 자체 결정론적 일치로만 증명하므로 판정기를 거치지 않는다.

## 3. 상태 기록

세 가지를 독립적으로 기록한다.

| 대상 | 필드 | 값 |
|---|---|---|
| Intent 실행 | `intents[].state`, `status_reason` | done / blocked(`completion_conditions_not_met`, `policy_blocked`, `policy_restricted`, …) |
| Goal/Objective | `goal_states[].state`, `.reason`, `objectives[].assessment_state`, `.assessment_reason` | met / partially_met / unmet / inconclusive / policy_limited |
| 완료 주장 판정 | `goal_claims[]` | verified / refused / unverified + reason, basis(deterministic/semantic), evidence |
| Finding 검증 | `verification_shadow` | 기존 Shadow 그대로 |

Run 세션이 끝나면(운영자 일시정지 제외) 열린 목표는 `inconclusive`(또는 정책 거부가 있었고 다른 근거로 확립되지 않았으면
`policy_limited`)로 결론 짓고 사유를 남긴다. task는 terminal로 바꾸지 않으므로 재개는 그대로 가능하다. `unmet`은
운영자의 명시적 포기에만 쓴다. Finding 수는 어떤 상태의 기준도 아니다.

## 4. 일반 환경 목표

개방형 점검 목표는 Objective의 coverage(합의된 점검 범위)로 표현한다. coverage 항목은 독립 coverage 판정자가 실제로
점검했다고 인정한 경우에만 covered가 된다. 전부 covered이고 자유문 조건이 없으면 Finding이 없어도 목표 달성이다.
일부만 covered이면 partially_met과 미점검 항목(`coverage_gaps: …`)을 기록한다. coverage가 없는 자유 형식 목표는 의미
판정이 목표 원문을 기준으로 확인한다.

## 5. 검증

- 신규: `tests/test_goal_completion.py` (21개). 7절의 거짓 완료, 정상·부분 완료, 검증·정책·오류·운영자 중단 사례마다
  Goal/Objective/Intent/판정/종료 사유를 각각 확인한다.
- 갱신: `tests/test_pipeline_continuity.py` — 주장이 판정을 통과해야 완료된다.
- 모델과 의미 판정자는 스크립트다(`metrics_judge`: 인용 관측 발췌에 메트릭 본문이 있을 때만 satisfied). 판정 경로의
  배선을 검증하며, 실제 모델의 계획·판정 품질은 검증하지 않는다.

## 6. 남은 한계

- 실제 모델 E2E 미실시: 이 환경에 Docker와 승인된 모델 API 키가 없다.
- 의미 판정의 정확도는 실제 모델에 달려 있다. 판정자는 필터된 발췌(최대 2KB, 관측 8개)만 본다.
- Finding 검증 결과(Shadow)는 저장소에 영속되지 않으므로, Finding 인용은 항상 그 관측 Fact로 판정한다.
- Console 제품 테스트 66건이 HEAD에서부터 실패한다(대부분 operator control 게이트 도입 후 갱신되지 않은 테스트의 403,
  일부 `impact_policy`/`environment` KeyError). Goal 판정과 무관하며 이번 단계에서 수정하지 않았다.
