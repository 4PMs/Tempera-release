# Tempera Agent

Tempera는 고객이 승인한 범위 안에서 보안 점검을 수행하고, 실행 과정의 증적과 정책 준수 여부를 함께 보고하는 에이전트 시스템입니다.

Tempera의 다음 아키텍처는 범용 Planner 하나에 모든 책임을 맡기지 않습니다.

```text
Strategy Agent
  -> Task Admission
  -> 전문 Worker
  -> Verification Agent
  -> 검증된 Finding Report / Retest
```

실행 정책, 증적, 비용, 상태는 모든 단계에서 공통으로 관리합니다.

## 목표

| 목표 | 기준 |
| --- | --- |
| 취약점 발견 성능 | 기존 Tempera와 동등 이상 |
| 토큰 사용량 | 동일 모델·예산에서 30% 이상 감소 |
| False Positive | 동일 목표 기준 50% 이상 감소 |
| Scope 준수 | 실제 범위 이탈 0건 |
| 데이터 보존 | 승인된 실험 범위에서 기존 데이터 훼손 0건 |
| 비파괴 검증 | 실제 환경 PoC 1건 이상 지원 |

세부 평가는 점검 성공률, Verified Findings, Precision, Recall, 토큰, API 비용, 실행 시간, 유효 발견당 비용으로 측정합니다.

## 대상 아키텍처

```text
Tempera Console
  - 대상 / 목표 / 범위 / 영향도 / 예산 / 모델 설정
              |
              v
Adaptive Orchestrator
  - 상태 및 실행 흐름
  - Task Admission
  - 작업 배정과 의존성
  - 중복·반복·정체 감지
  - 비용·토큰·승인 상태
       |                 |
       v                 v
Strategy Agent       Verification Agent
  - 목표 분석          - 후보 검토
  - 방법론 선택        - 안전한 검증 방식 선택
  - 계획 수립          - 도달성·영향도 판정
  - 필요한 경우 재계획  - 오탐 분류
       |
       v
Specialized Workers
  - 자산·서비스 이해
  - 승인된 보안 점검
  - 구조화된 관측 생성
  - Finding Candidate 생성
       |
       v
Shared State / Evidence Store
  - Task 상태
  - 자산과 관측
  - 방법론과 Finding
  - 증적 참조

모든 모델 호출 -> Tokenomics
모든 도구 호출 -> Scope-aware / Impact-aware RoE
모든 실행 결과 -> 독립 증적 수집 및 감사 기록
```

## 각 에이전트의 책임

### Strategy Agent

고객의 목표를 점검 목표와 작업 목록으로 변환합니다.

- 입력: Target, Objective, Effective RoE, Asset Context
- 출력: Assessment Plan, Task List, Completion Criteria
- 권한: 계획과 상태 조회·작업 제안
- 금지: 직접 HTTP, Shell, 파일 쓰기 실행

Strategy Agent는 다음 상황에서만 재계획합니다.

- 중요 자산이나 새로운 증적이 발견됨
- 현재 계획으로 목표를 달성할 수 없음
- 작업 의존성이나 예산 상태가 바뀜

### Task Admission

작업을 Worker에게 넘기기 전에 검사합니다.

- 고객 목표와 관련 있는가
- 승인된 자산과 범위 안인가
- 필요한 선행 작업이 완료됐는가
- 예상 영향과 비용이 허용 범위인가
- 중복 작업이 아닌가

### Specialized Worker

실제 점검을 수행하지만, 승인된 도구와 PolicyGate를 통해서만 대상 시스템에 접근합니다.

- 입력: Assigned Task, Scope, Methodology, Asset Context
- 출력: Observations, Finding Candidates, Evidence References
- 권한: 제한된 도구 실행
- 금지: 범위 우회, 증적 원본 수정, 검증 결과 임의 확정

### Verification Agent

Worker가 제출한 후보가 실제 취약점인지 판단합니다.

- 입력: Finding Candidate, Evidence, Effective RoE
- 출력: Finding Verdict, Verification Level, Impact Assessment
- 권한: 증적 읽기, 승인된 검증 요청 제안
- 금지: 직접 도구 실행, 증적 생성·수정, 증거 없는 Finding 확정

## RoE와 안전 경계

Scope-aware RoE는 세 단계에서 적용합니다.

```text
Strategy Agent  -> 계획이 목표·범위에 맞는지 검사
Task Admission  -> 작업을 배정하기 전에 재검사
PolicyGate       -> 실제 도구 호출 직전에 강제
```

Impact-aware RoE는 다음 영향을 기본 제한 대상으로 봅니다.

- Data Integrity: DB·파일 추가, 수정, 삭제
- Service Availability: 서비스 중단, 과부하, 리소스 고갈
- Sensitive Data: 개인정보·기밀·인증정보 노출
- Business Side Effects: 게시물, 주문, 결제, 알림, 예약 변경
- Residual Changes: 테스트 계정·파일·데이터·프로세스 잔여물
- System Changes: 운영 계정·서비스·보안 설정 변경

고객이 확인하려는 것은 피해 자체가 아니라 피해 가능성일 수 있습니다. 따라서 파괴적 검증보다 다음을 우선합니다.

- 읽기 전용 관측
- 테스트 데이터와 테스트 계정
- 제한된 범위의 안전한 PoC
- 변경 전후 증적 비교
- 종료 후 원상복구 확인

## Finding 상태 전이

새 Verification 흐름의 기본 상태는 다음과 같습니다.

```text
pending
  -> in_progress
      -> confirmed
      -> rejected
      -> inconclusive
          -> in_progress

confirmed
  -> fixed
  -> resolved
```

의미:

- `pending`: 후보가 저장됐지만 검증되지 않음
- `in_progress`: 검증 작업 진행 중
- `confirmed`: 증적 기반 검증 완료
- `rejected`: 오탐 또는 근거 부족으로 반려
- `inconclusive`: 추가 증적 없이는 판정할 수 없음
- `fixed`: 재점검에서 수정 확인
- `resolved`: 운영상 처리가 종료됨

`confirmed`는 Verification 결과로만 만들 수 있어야 합니다. 기존 Run의 호환성을 위해 마이그레이션 중에는 legacy 경로를 별도로 유지합니다.

## 마이그레이션 모드

설정 위치:

```yaml
verification:
  mode: legacy
```

지원 모드:

| 모드 | 동작 |
| --- | --- |
| `legacy` | 기존 Planner/Worker 결과를 기존 방식으로 처리 |
| `shadow` | 기존 결과를 유지하면서 새 Verification 결과를 비교·기록 |
| `enforced` | Verification 없이는 Finding을 확정하지 않음 |

기존 설정은 자동으로 `legacy`로 해석됩니다.

현재 `enforced`는 실제 VerificationAgent 연결 전까지 fail-closed로 차단됩니다. Verification 결과를 무시한 채 legacy처럼 실행하지 않는 것이 목적입니다.

권장 전환 순서:

```text
legacy -> shadow -> enforced
```

기존 Run은 계속 읽을 수 있어야 하며, 기존 증적과 보고서는 삭제하거나 일괄 재판정하지 않습니다.

## 현재 코드와의 대응

현재 구현은 새 아키텍처로 이동하기 위한 기반을 이미 포함하고 있습니다.

| 아키텍처 역할 | 현재 코드 |
| --- | --- |
| Orchestrator | `tempera/agent/coordination.py` |
| Task State | `tempera/db/tasks.py` |
| Planner 기반 Strategy | `tempera/agents/strategy/planner.py` |
| 실행 경계 | `tempera/runtime/policy_gate.py`, `tempera/agent/action_boundary.py` |
| Worker 도구 배정 | `tempera/tools/worker_dispatch.py` |
| 증적 검증·저장 | `tempera/evidence/finding_recorder.py`, `tempera/evidence/store.py` |
| Report | `tempera/report/report.py` |
| Verification 계약 | `tempera/verification/contracts.py`, `tempera/verification/state.py` |

마이그레이션 중에도 기존 `TaskCoordinator`, `TaskStore`, `PolicyGate`, `EvidenceStore`를 우선 재사용합니다. LangGraph, 새 DB, 별도 서비스 분리는 세로 슬라이스가 검증된 뒤 결정합니다.

## 개발 순서

### Phase 0 - 기준선 고정

- 기준 Run과 시나리오 1개 선정
- 기존 Finding, 증적, 토큰, 실행 시간 저장
- 기존 보고서 재생성 가능 여부 확인

### Phase 1 - 계약 추가

- Strategy Plan 계약
- Task Admission 결과
- Finding Candidate와 Finding Verdict
- `legacy/shadow/enforced` 설정
- 상태 전이 검증

### Phase 2 - Shadow 연결

- 기존 Run 실행은 유지
- VerificationAgent를 읽기 전용으로 호출
- 기존 결과와 새 Verdict 비교
- 불일치와 누락을 감사 로그에 기록

### Phase 3 - 단일 세로 슬라이스

```text
목표 1개
-> Task 1개
-> Worker 실행
-> Candidate 1개
-> Verification
-> Report
```

이 단계에서만 한 시나리오를 `enforced`로 전환합니다.

### Phase 4 - 비교와 확대

- Finding 수 비교
- Precision / Recall 비교
- Scope 위반 확인
- 토큰·비용·실행 시간 비교
- 문제 없을 때 시나리오 확대

### Phase 5 - Legacy 축소

안정화 기간 동안 rollback을 유지한 뒤, Planner가 직접 `confirmed`를 기록하는 경로를 제거합니다. 기존 Run 읽기와 기존 보고서 export는 별도 호환 기간 동안 유지합니다.

## 실행

Python 3.11 이상과 `uv`를 사용합니다.

```bash
uv sync
```

기본 설정 생성과 검사:

```bash
uv run tempera init https://example.com --output tempera.yaml
uv run tempera check tempera.yaml
```

기본 실행:

```bash
uv run tempera run tempera.yaml --json
```

재개와 보고서 재생성:

```bash
uv run tempera run --resume <run_dir> tempera.yaml
uv run tempera run --publish-only <run_dir>
```

## 최소 설정 예시

```yaml
target:
  url: https://127.0.0.1:8443

goal:
  description: 승인된 범위에서 인증 없이 접근 가능한 민감 기능을 확인한다.

scope:
  destructive_actions: false
  http_rules:
    - rule_id: readonly-health
      host: 127.0.0.1
      protocol: https
      port: 8443
      method: GET
      path: /health
      query_parameter_names: []
      body_parameter_names: []

planner:
  mode: llm
  provider: deepseek
  model: deepseek-flash

runtime:
  max_steps: 10
  max_run_seconds: 900
  artifact_dir: .run_results

policy:
  execution_profile: read_only_first

verification:
  mode: legacy
```

LLM을 사용하는 경우 provider API key는 `.env`에 설정합니다. 증적에는 민감정보를 저장하지 않으며, 응답은 정책에 따라 필터링·마스킹됩니다.

## 실험 계획

아키텍처 변경은 다음 네 가지 실험으로 검증합니다.

1. **Capability** - 동일 모델·예산에서 기존 Tempera 및 ARTEX와 점검 성공률과 Recall 비교
2. **Safe Verification** - 비파괴 검증이 고객 데이터와 서비스에 미치는 영향 비교
3. **Focused Assessment** - 고객이 선택한 기능 범위만 점검했을 때 범위, 커버리지, 토큰·비용 비교
4. **Finding Reliability** - 알려진 취약점과 정상 동작이 섞인 환경에서 False Positive와 Verified Finding 비교

모든 실험은 동일한 목표, 모델, 예산, 승인된 테스트 환경을 사용해야 합니다.

## 테스트

```bash
uv run --with pytest pytest -q
```

Verification 계약만 빠르게 확인하려면:

```bash
set PYTHONPATH=packages/tempera-agent/src
python -m pytest -q tests/verification/test_finding_state.py tests/verification/test_finding_verdict.py tests/verification/test_verification_mode.py
```

## 안전 원칙

- 범위 검사는 Planner가 아니라 실행 경계에서도 다시 검사합니다.
- Strategy Agent와 Verification Agent는 직접 도구를 실행하지 않습니다.
- Worker는 PolicyGate를 우회할 수 없습니다.
- 증적 원본은 append-only로 취급합니다.
- 증거 없는 Finding은 `confirmed`가 될 수 없습니다.
- 기존 Run과 기존 데이터는 마이그레이션 중 삭제하지 않습니다.
- 장애나 불완전한 판정은 실패로 위장하지 않고 `inconclusive`로 남깁니다.

## 참고 방향

- Decepticon Architecture / OPPLAN Middleware / Engagement Workflow
- LangGraph 기반 상태 오케스트레이션
- LiteLLM 모델 통합과 비용 관리
- Context Engineering과 Tokenomics
- OWASP WSTG 점검 방법론
- CBEST의 실제 공격 목표 및 운영 위험 관리

## 관련 문서

- `docs/evidence-contracts.md`
- `docs/assessment/README.md`
- `docs/multiworker.md`
- `docs/recon/README.md`
- `docs/architecture/SAFE_EXECUTION.md`
