# Tempera-Agent

Tempera-Agent는 허가된 HTTP(S) 대상에서 동작하는 evidence 기반 보안 검증
에이전트입니다. 기본 실행 경로는 ARTEX에서 이식한 task·intent·evidence 저장소와
Planner/Worker 조정기를 사용합니다. 기본 자동 평가는 HTTP GET 읽기 행동을 사용합니다.
별도 시나리오 경로는 명시적 1회 승인 후 POST 요청을 실행할 수 있습니다.

## 핵심 구조

```text
TaskStore (goals, constraints, intents)
  -> AssessmentPlanner
  -> TaskCoordinator
  -> ActionBoundary (ScopeGuard, RestraintEngine, ROE-RS)
  -> EvidenceStore / AssetStore
  -> report.md
```

주요 구현은 `tempera/agent/`, `tempera/db/`, `tempera/evidence/store.py`,
`tempera/report/report.py`, `tempera_defense/`에 있습니다. 작업 그래프와 제약은
`<run_dir>/tasks.sqlite3`에, ROE-RS를 통과한 응답은 `<run_dir>/evidence/`에 저장됩니다.

## 설치

Python 3.12 이상과 `uv` 사용을 권장합니다.

```bash
uv sync
```

LLM Planner를 사용할 경우 `.env.example`을 참고해 provider별 API key를
설정합니다.

## 실행

```bash
uv run tempera init https://example.com --output tempera.yaml
uv run tempera check tempera.yaml
uv run tempera run tempera.yaml
```

ROE-RS 실패는 응답이나 모델 출력 대신 안전한 진단 코드로 기록됩니다.
`filter_timeout`은 모델 호출 시간 초과, `filter_uncertain`은 모델이 유효한
`UNCERTAIN` 결정을 반환한 경우, `filter_model_unavailable`은 Ollama 연결 또는
HTTP 실패, `filter_invalid_model_response`는 사용할 수 없는 모델 응답을 뜻합니다.
입력 제한 및 형식 문제는 `filter_input_rejected` 또는
`filter_unsupported_content`, 예상하지 못한 예외는 `filter_internal_error`로
기록됩니다. 필터링은 성공했지만 증거 저장에 실패하면 `filter_capture_failed`로
별도 기록됩니다. 이 코드는 JSON 결과의 `actions[].status`와 관련 fact에서 확인할
수 있으며, 원본 응답과 상세 예외 메시지는 포함하지 않습니다.

`policy.review_planner_response`를 켜면 각 Planner 정책 검토를
`<run_dir>/planner-policy-audit.jsonl`에 한 줄씩 기록합니다. `report.json`의
`planner_policy_audit`가 이 파일을 가리킵니다. 모델 판정, 최종 게이트 판정,
사유 코드, 검증된 ROE 인용의 시작 줄 번호를 남기며 원본 응답이나 인용문은
저장하지 않습니다. `IN_SCOPE`가 아닌 제안은 여전히 차단합니다.

`tempera init`은 생성한 YAML 옆에 같은 이름의 `.roe.txt` 정책 파일을 만들고,
`roe_rs.enabled: true` 설정으로 연결합니다. 예를 들어 `--output assessment.yaml`은
`assessment.roe.txt`를 생성합니다. 기존 정책 파일은 `--force`를 사용해도
덮어쓰지 않습니다. 기본 ROE-RS 판정 모델은 로컬 Ollama의 `qwen3:4b`이며,
필요하면 생성된 YAML의 `roe_rs.model`과 `roe_rs.base_url`을 수정합니다.
생성 설정은 한 모델 턴에서 최대 4개의 독립적인 도구 호출을 받아 원자적으로
검증하며, 기본 4개 Worker가 승인된 intent를 병렬 실행합니다. `--worker-count`로
동시 실행 수를 조정할 수 있고 기본 action-step 예산은 10입니다.

`tempera init`이 만드는 기본 설정은 API key가 필요 없는 `state_based`
Planner와 HTTP(S) action만 사용합니다. 기본 `tempera run`은 Python task DB에
첫 HTTP 관측과 필터링된 증거를 저장합니다. 일반 평가 목표는 이 관측만으로
증명되지 않으므로 `waiting` 상태와 종료 코드 2를 반환합니다. ROE-RS를
설정하지 않으면 응답 본문은 저장하지 않습니다. 실행 기록은
`tempera work <run_dir>`로 조회합니다. LLM Planner는 생성된 config의
`planner.mode`와 provider/model을 명시적으로 수정해 실행합니다.
`llm` 모드의 Python Planner는 필터링된 관측을 읽어 후속 HTTP GET intent를
만들고 근거 ID로 목표를 증명합니다. 단계 제한에 도달한 작업은
`tempera run --resume <run_dir>`로 같은 task에서 이어서 실행합니다.
보고서는 작업 DB의 자산과 확정된 Finding에서 `report.md`로 생성하며,
`tempera run --publish-only <run_dir>`로 다시 생성할 수 있습니다.
`tempera task <run_dir> show|pause|resume|reopen-intent|abandon-goal`로
저장된 작업 상태를 조회하거나 제어합니다.

반복 작업은 워크스페이스 템플릿으로 저장할 수 있습니다.

```bash
uv run tempera template --workspace .run_results add "Site review" "Review task" "Read response status"
uv run tempera template --workspace .run_results list
```

반환된 `id`를 `goal: {template_id: <id>}`에 지정하면 `run`이 템플릿의 설명과
목표를 복사해 task를 만듭니다. 실행 중 템플릿을 수정하거나 삭제해도 이미 생성된
task는 복사한 목표를 유지합니다.

자유형 제약은 `llm` Planner에서 `goal.constraints`에 문자열(금지) 또는
`{kind: allow|deny, text: ...}` 형식으로 지정합니다. 제약은 task에 저장되고
Planner에 전달됩니다. 경로·메서드처럼 실행 직전에 반드시 강제할 조건은
`scope.http_rules`에 정확한 HTTP 규칙으로 지정합니다. 작업을 일시정지한 뒤
`tempera task <run_dir> add-constraint --kind deny --text "..."`로 제약을 추가하고,
`update-constraint <id>` 또는 `delete-constraint <id>`로 수정할 수 있습니다.

일시정지하거나 종료한 평가 작업은 검증 가능한 로컬 패키지로 복사할 수 있습니다.

```bash
uv run tempera archive <run_dir> task.tar.gz
uv run tempera restore task.tar.gz <new_run_dir>
```

LLM 설정을 사용한 작업에는 저장된 근거만 읽는 곁질문을 할 수 있습니다.
`uv run tempera ask <run_dir> "관측된 상태는?"`와
`uv run tempera ask <run_dir> --history`를 사용합니다. `--new-session`으로
독립 대화를 만들고 `--session <id>`로 이어갈 수 있습니다. 곁질문은 도구를 실행하지 않습니다.

`tempera review-candidate candidate.json --provider deepseek`는 저장된 API·소스
스캐너 후보 하나만 근거와 함께 분류합니다. 실제 공격 검증이나 Finding 확정은 하지
않습니다. `tempera closed-loop comparison.json`은 라벨이 있는 개선용·평가용 JSONL
자료의 규칙을 오프라인에서 비교합니다. 실제 탐지 배포나 실환경 검증은 수행하지 않습니다.

로컬 작업 조회 API와 간단한 화면은 `TEMPERA_API_TOKEN` 환경 변수에 24자 이상의
토큰을 설정한 뒤 `uv run tempera serve --workspace .run_results`로 시작합니다.
기본 주소는 `http://127.0.0.1:8765`이며 작업 생성·조회·상태 변경·재검증 시작
API에는 Bearer 토큰이 필요합니다.

추가 이식 경로: `tempera traffic <run_dir>`는 ROE-RS 처리 후 보관된 HTTP 캡처의
메타데이터를 조회합니다. `tempera intercept <run_dir> pending`으로 승인 대기 중인
요청을 확인하고 `intercept <run_dir> decide <id> --allow`로 1회 승인합니다.
`tempera scenario-read <config.yaml> <steps.json>`은 읽기 전용 시나리오를 실행하고,
`tempera scenario-http <config.yaml> <steps.json>`은 승인 대기에서 멈춘 뒤
`tempera scenario-resume <run_dir> <config.yaml>`으로 같은 task를 이어갑니다.
`tempera retest <run_dir> start <finding_id>`로 원래 Finding을 고정하고,
`retest <run_dir> execute <retest_id> <url>`로 후속 task의 필터링 근거를 얻은 뒤
`retest ... finish <retest_id> --verdict fixed --summary "..." --evidence-sha256 <sha256>`로
재검증 판정을 기록합니다.

`tempera hunt-match <input.json>`은 저장된 위협 동향과 자산 제품명을 대조하고,
`tempera hunt-verify <workspace> <task_id> <design.json>`은 저장된 Splunk 원문 참조와
수집 범위로 헌팅 단계를 검증합니다. `tempera purple-replay`와 `tempera closed-loop`는
Finding 버전에 묶인 오프라인 탐지 평가를 보관하고 `tempera purple-compare`는
같은 로그의 규칙 변경 전후를 비교합니다. `tempera skill [name]`은 번들
스킬을 조회합니다. `tempera mcp --server <name> --url <https-url>`은 도구를 발견하며,
단일 도구 호출에는 `--tool <name> --arguments <json> --approve`가 필요합니다.

`tempera notify-preview <run_dir> <finding_id>`는 알림 메시지를 로컬에서 만들고,
`tempera notify-dispatch <run_dir> --url <https-url> --send`는 Finding outbox를 전송합니다.
`tempera enrich-due <run_dir>`는 대기 중인 DNS 보강 작업을 처리합니다.
`tempera stage-update <wheel.whl> <SHA256SUMS> <stage_dir>`는 검증된 Python 휠을
준비하고 `tempera activate-update <stage_dir> <deployment_dir>`는 휠 교체 슬롯을
만듭니다. 이 경로들은 ARTEX 전체 기능의 부분 이식입니다. 현재 범위와 남은 검증은
`docs/deployment.yaml`의 `implementation_progress`에 기록합니다.

```bash
uv run tempera run tempera-llm.yaml
```

### 로컬 탐지 규칙 평가

`replay.yaml`에 평가에 사용할 규칙과 두 로그 파일을 지정합니다. 경로는 설정 파일의 위치를 기준으로 해석합니다.

```yaml
kind: defense_replay
workspace: replay-results
rule: rule.json
target_logs: target.jsonl
control_logs: control.jsonl
```

`rule.json`에 ARTEX v1 규칙을 넣습니다. 예를 들어
`{"version":1,"all":[{"field":"audit.action","op":"eq","value":"blocked"}]}`입니다.
이 규칙의 검증용 예시로 `target.jsonl`에는 `{"audit.action":"blocked"}`를,
`control.jsonl`에는 `{"audit.action":"allowed"}`를 각각 한 줄로 넣습니다.

```bash
uv run tempera check replay.yaml
uv run tempera run replay.yaml --json
uv run tempera work replay-results --task 1
```

`work`의 마지막 인자에는 `run`이 반환한 `task_id`를 사용합니다.
`run`이 평가를 정상적으로 저장하면 종료 코드가 0이며, 규칙의 판정은
`evaluation.verdict`의 `pass`, `fail`, `inconclusive`로 확인합니다.
실패 Finding은 로그의 해시와 이벤트 위치를 가리킵니다. 원본 로그는 입력 파일에 남으며
같은 워크스페이스에 동일한 입력을 다시 제출하면 기존 task와 Finding을 반환합니다.

### 실제 Docker 상태를 읽는 방어 에이전트

`agent.yaml`에서 확인할 로컬 컨테이너와 모델을 지정합니다. 실행 중인 컨테이너의 프로세스
상태와 Docker에 등록된 health check 결과를 읽을 수 있습니다.

```yaml
kind: defense_agent
workspace: agent-results
container: my-service
objective: availability
provider: ollama_local
model: my-installed-model
```

`objective`는 `lifecycle`, `health`, `availability`를 지원합니다. `availability`는
프로세스가 실행 중일 때 health 상태까지 확인합니다. Windows에서는 Docker Desktop의 Linux 엔진을
사용합니다. Cloud 모델을 쓰려면 `provider`를 `ollama_cloud`로 설정하고 환경 변수나 현재 폴더의
`.env`에 `OLLAMA_API_KEY`를 제공하세요. 모델에 전달하는 서비스 관측은 상태 코드로 제한합니다.

```bash
uv run tempera check agent.yaml
uv run tempera run agent.yaml --json
uv run tempera work agent-results --agent-task 1
```

마지막 명령에는 실행에서 받은 `task_id`를 넘깁니다. 같은 설정도 실행할 때마다 새 task를
만들어 그 시점의 상태와 증거를 저장합니다.

## 설정 예시

```yaml
target:
  url: https://127.0.0.1:8443

planner:
  mode: llm
  provider: deepseek
  allowed_action_types:
    - http_request

scope:
  destructive_actions: true
  # container mode에서 shell action을 허용할 명시적 container ID
  allowed_container_ids: []
  # 선택 사항: 선언하면 정확히 한 HTTP rule과 일치해야 합니다.
  http_rules:
    - rule_id: readonly-health
      host: 127.0.0.1
      protocol: https
      port: 8443
      method: GET
      path: /health
      query_parameter_names: []
      body_parameter_names: []

runtime:
  max_steps: 10
  max_run_seconds: 900
  execution_mode: web
  artifact_dir: .run_results
  response_body_limit: 524288
  request_budget:
    max_requests: 20
    max_requests_per_host: 10
    min_interval_seconds: 0.0
    max_retries: 0
    retry_backoff_seconds: 0.25
    max_retry_delay_seconds: 8.0
  surface_expansion:
    max_candidates: 128
    max_depth: 5
  web_workflow:
    max_steps: 8

policy:
  execution_profile: autonomous
```

`autonomous` profile에서는 target에서 파생된 host/protocol/port와 명시된
container 경계 안의 행동을 위험도만으로 차단하거나 매번 사람 승인으로
전환하지 않습니다. POST와 상태 변경 행동도 동일한 scope/evidence 경로로
실행됩니다.

ROE가 제공된 실행에서는 다음처럼 opt-in합니다. `read_only_first`는 기존
설정과 호환되는 `roe` alias입니다.

```yaml
policy:
  execution_profile: roe

scope:
  destructive_actions: false

hitl:
  allow_console_decision: true
  execute_after_approval: true
  allow_web_post: true
  allowed_web_post_paths:
    - /login
```

HTTP host, protocol, port는 `target.url` 하나에서 파생됩니다. 외부 config에
`scope.allowed_hosts`/`allowed_protocols`/`allowed_ports`를 반복해서 적지
않습니다. 이전 config의 세 필드는 호환성 검증용으로만 읽으며 target과
충돌하면 거부되고, 실행 권한을 넓히는 데 사용되지 않습니다.

`ScopeGuard`는 HTTP target을 정규화한 뒤 파생된 host, protocol, port를 검사합니다.
`scope.http_rules`가 있으면 method, path, query/body parameter 이름과
`session_ref` 조건도 정확히 일치해야 합니다. Scope 실패는 HITL 승인 여부와
무관하게 `ExecutorRouter` 호출 전에 종료됩니다. LLM parser의 host 검사는 조기
필터일 뿐이며, 실행 권한의 최종 경계는 Runtime의 `ScopeGuard`입니다.
Shell action은 `scope.allowed_container_ids`에 명시된 container만 허용합니다.
Exact path rule은 URL/server normalization으로 권한 대상이 달라질 수 있는
encoded path, dot segment, backslash, 중복 slash를 거부합니다.

`request_budget`은 실제 HTTP wire attempt만 계산합니다. 실패한 요청과 read-only
retry도 각각 한 번으로 계산하지만, Scope/Restraint/HITL 또는 예산 자체에 의해
전송 전에 차단된 Action은 계산하지 않습니다. GET/HEAD/OPTIONS만 제한적으로
재시도할 수 있으며 POST와 상태 변경 요청은 자동 재시도하지 않습니다.
`max_retries`는 최대 5회, `retry_backoff_seconds`는 최대 10초이며 지수
backoff의 개별 대기는 `max_retry_delay_seconds`(기본 8초, 최대 30초)에서
제한됩니다.

`max_run_seconds`는 Runtime의 기본 900초 cooperative deadline입니다.
Deadline에 도달하면 새 Action 실행과 후속 planner loop를 중단하고 request
budget도 `run_deadline_exceeded` 사유로 정지합니다. 이미 진행 중인 동기 외부
호출은 해당 호출에 설정된 timeout까지 반환을 기다릴 수 있습니다.

`response_body_limit`은 응답 capture 크기만 제한하고 실행을 중단하지 않습니다.
`surface_expansion` 상한은 추가 discovery 후보를 버릴 뿐 이미 저장된 Evidence를
삭제하지 않습니다. `web_workflow.max_steps`에 도달하면 다음 workflow Action을
만들거나 전송하지 않습니다. 이 제한들은 Scope를 확대하거나 승인되지 않은
POST를 허용하지 않으며, DNS/IP 수준 egress 강제를 대신하지 않습니다.

### 범용 container shell 실행

필요한 환경에서는 Docker SDK 기반의 `ContainerShellExecutor`를 사용할 수
있습니다. 이 기능은 명시된 container 안에서만 명령을 실행하며 host shell이나
Docker CLI로 fallback하지 않습니다.

```yaml
planner:
  mode: llm
  allowed_action_types:
    - http_request
    - shell_command

runtime:
  execution_mode: container
```

`shell_command` proposal에는 `command`와 `container_id`가 모두 필요합니다.
실행하려면 Docker SDK가 설치되어 있고 대상 container가 존재해야 합니다.

## 테스트

```bash
uv run --with pytest pytest -q
```

Container shell 경계만 빠르게 확인하려면 다음 테스트를 실행합니다.

```bash
uv run --with pytest pytest -q tests/unit/executor/test_container_shell_executor.py
```

## 관련 문서

- `docs/multiworker.md`
- `docs/assessment/README.md`
- `docs/recon/README.md`
- `docs/evidence-contracts.md`
- `docs/deployment.yaml`

## 실행 경계

- 명시된 host, port, scheme 밖으로 scope를 확대하지 않습니다.
- 기본 `autonomous` profile은 target scope 내부에서 위험도/HITL을 강제하지
  않습니다. `roe`/`read_only_first` profile에서만 `RestraintEngine`과 HITL
  제한을 적용합니다.
- `shell_command`는 container mode와 명시적 `container_id` 없이는 실행되지
  않습니다.
- 실행 결과는 evidence로 남기며, 로그에는 기본적인 secret redaction을
  적용합니다.
- HTTP redirect는 자동 추적하지 않고 `Location`을 별도 후보로 기록한 뒤
  scope와 restraint 검사를 다시 통과시킵니다. redirect discovery 깊이는
  `runtime.surface_expansion.max_depth`로 제한합니다.
- HTTP transport는 `HTTP_PROXY`/`HTTPS_PROXY`/`.netrc`를 상속하지 않습니다.
  proxy가 필요한 경우 `runtime.http_proxy_url`에 credential 없는 HTTP(S) URL을
  명시해야 합니다.
- 인증 session은 `runtime.http_sessions.<ref>.origin`의 정확한
  scheme/host/port에만 사용할 수 있으며 LLM에는 실제 credential 대신 ref만
  전달합니다.
- hostname scope 검사는 DNS rebinding 방지를 보장하지 않습니다. 연결 IP와
  egress를 강제해야 하는 운영 환경에서는 별도 Gateway/firewall 경계가
  DNS resolution과 실제 연결 목적지를 통제해야 합니다.
