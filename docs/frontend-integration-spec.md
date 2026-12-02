# 프런트엔드 연동 명세 (릴리스 `20261202.1-steer`)

이 문서는 Console 프런트엔드 담당자를 위한 API 계약과 화면 연결 명세입니다. 이 저장소에는 프런트엔드를 새로 만들거나 고치는 변경이 없습니다.

## 1. 소스와 빌드 산출물의 관계 (확인한 사실)

- 저장소의 `apps/console/frontend/`에는 **빌드된 번들만** 있습니다(`index.html`, `assets/*.js` 1,309개, 이미지, 글꼴). React/TypeScript 원본은 없습니다.
- `docs/user-guide.md`는 원본 위치를 "인접한 `Tempera_proxmox_server/console/frontend`"라고 적고 있습니다. **이 PC에는 그 폴더가 없어** 확인하지 못했습니다. 원본을 가진 담당자가 필요합니다.
- Docker 이미지는 `COPY apps/console ./apps/console`로 번들을 그대로 담고, Console은 그 폴더를 정적 파일로 제공합니다. 번들의 파일별 SHA-256은 `apps/console/frontend.sha256`에 있습니다. 원본을 다시 빌드해 번들을 교체하면 이 해시 파일도 같이 갱신해야 합니다.
- 번들 파일이름에 해시가 붙어 있고 같은 화면의 구버전 파일이 함께 남아 있습니다(예: `LiveRunPage-*.js`가 여럿). 현재 쓰는 것은 `index.html`이 참조하는 진입점에서 이어지는 파일뿐입니다.

## 2. 이미 화면에 있고 실제 브라우저로 동작을 확인한 것

릴리스 코드(인증 켠 상태)에서 Chrome으로 확인했습니다. 근거: `tests/artifacts/eval-20261202-r2/flow/`의 스크린샷과 `flow.json`.

| 화면 요소 | 연결된 API | 확인한 내용 |
|---|---|---|
| 로그인 | 브라우저 기본 HTTP Basic | 화면 수정 없이 동작. 틀린 비밀번호는 401 |
| 지시 입력창 "에이전트에게 지시" | `POST /api/runs/{id}/prompts` | 접수, 전달, 반영 메시지가 대화에 표시됨 |
| 원형 버튼 **중단 (Esc)** | `POST /api/runs/{id}/pause` | 실제로는 **일시정지**입니다. 눌러 상태가 `paused`가 되고 안내가 "중단 요청됨 — … 재개"로 바뀜 |
| **재개** 버튼 | `POST /api/runs/{id}/resume` | `running`으로 돌아오고 같은 Run ID |
| **Run 종료** + 확인 창 | `POST /api/runs/{id}/stop` | `stopped`, 이후 대상 요청 0건 |
| 승인 카드 **한 번 승인 / 거부** | `POST /api/runs/{id}/approval`, `GET /api/runs/{id}/control` | 승인한 행동은 정확히 1번만 실행, 거부한 행동은 실행되지 않음 |
| 일시정지 중 입력창 "지시를 보내면 재개됩니다" | prompts 후 화면이 resume 호출 | 지시가 접수되고 Run이 재개되어 반영됨 |
| 보고서 탭, Word 내보내기 | `GET /api/runs/{id}/report`, `/report/export.docx` | 200, Finding 수 일치 |

> 이름 주의: 원형 버튼의 라벨(`중단`)은 동작(일시정지)과 다릅니다. 라벨을 "일시정지"로 바꾸는 것이 좋습니다. 확인 창의 문구 "이 Run을 종료할까요?"와 함께 보면 사용자가 헷갈리지 않습니다.

## 3. 화면 측 계약 (백엔드가 맞춘 것, 바꾸지 마세요)

1. `GET /api/runs/{id}/control`의 `pending`은 **가장 오래된** 대기 승인입니다. 화면은 가장 오래된 `pending` 카드를 보여 주고 `pending.action.approval_id`가 같을 때만 버튼을 켭니다. 이전에는 최신 건을 돌려줘서 워커 2개가 동시에 기다리면 두 버튼이 모두 꺼졌습니다.
2. `approval_requested` 이벤트(`/agent-events`)의 `approval_id`는 `ap-<행 번호>`이고 `control.pending.approval_id`와 같은 값입니다. 추가 필드: `reason_code`(예: `impact_require_approval`), `approver`(`human_only`).
3. 일시정지 중 지시를 보내면 백엔드는 지시를 `queued`로 기록만 하고, **화면이** 이어서 `resume`을 호출합니다(`Ke` 함수). 백엔드에서 자동 재개하지 않습니다.
4. `control.paused`는 `status == "paused"` 일 때 true 입니다.

## 4. 아직 화면이 없는 것 (API는 있음)

번들에서 아래 필드 이름(`coverage_states`, `verification_state`, `post_run`, `independent_evidence`, `human_only`, `instruction_state`)은 찾지 못했습니다. 화면이 없다는 뜻입니다. 지시 상태는 현재 **대화 메시지**로만 보입니다.

### 4.1 지시 상태 배지

`GET /api/runs/{id}/instructions` → `{"run_id", "instructions": [...]}`. 항목: `id`, `text`, `state`, `reason`, `created_at`, `processing_at`, `finished_at`, `intent_ids`(JSON 문자열), `superseded_intent_ids`(JSON 문자열).

| state | 표시 제안 |
|---|---|
| `queued` | 접수됨 |
| `processing` | Strategy에 전달됨 |
| `applied` | 계획에 반영됨 (`reason`이 `partly_refused: …`이면 일부만 반영) |
| `rejected` | 거부됨 — `reason` 코드: `attempts_to_change_policy`, `attempts_to_decide_approvals`, `outside_scope:<host>`, `run_stopped`, `plan_refused: …`, `too_long`, `empty_instruction` |
| `failed` | 반영 실패 — `planner_error:<종류>` |

이벤트 스트림에도 같은 정보가 `message` 이벤트(`instruction_id`, `instruction_state` 필드 포함)로 흐릅니다.

### 4.2 Coverage

`GET /api/runs/{id}/orchestration` → `objectives[]`: `objective_id`, `text`, `status`(`open|in_progress|partially_covered|covered|met`), `coverage[]`(`item`, `state`, `intent_id`, `evidence_refs`), `gaps[]`, `evidence_refs`.

`coverage[].state`: `open`(미시도), `attempted`(시도했으나 인정 안 됨), `blocked`(정책 차단), `failed`(실패), `observed`(대상을 봤지만 점검 판정 없음), `covered`(독립 판정이 점검했다고 인정). **`covered`만 목표 완료에 쓰입니다.** 전부 `covered`여도 `status`가 `met`이 아닐 수 있습니다(완료 조건이 따로 있는 경우).

### 4.3 Finding 독립 검증

`GET /api/runs/{id}/finding-verification` → `post_run`(Run 종료 후 Gateway 대조): `independent_evidence`(봉인된 manifest 확인 여부), `metrics`(`verified`, `refuted`, `contradicted`, `insufficient`, `total`), `correlation`(`declared_action_count`, `observed_event_count`, `matched_count`), `findings[]`(각각 `verification_state`, `verdict.reasons`, `verdict.evidence_provenance`), `closure`(봉인과 검증 단계의 상태).

표시 제안: Finding마다 `verified`(독립 증적과 일치), `증적 부족`, `모순`, `반박`. **이 값은 Finding 확정이 아닙니다**(`counts_as_confirmed`는 항상 false).

### 4.4 Gateway 증적

`GET /api/runs/{id}/gateway-evidence` → `integrity`(봉인 무결성), `manifest`(이벤트 수, 해시, 상태), `available_files`.

### 4.5 승인 카드의 권한 표시

`approval_requested.approver == "human_only"`이면 "사람만 승인 가능(업무 영향 정책)" 문구를 카드에 보여 주세요. AI 판정은 참고 의견만 냅니다(`reason`은 `AI recommendation (not a decision): …`으로 시작).

### 4.6 Worker와 사용량

`GET /api/runs/{id}/orchestration` → `worker_count`, `workers[]`, `intents[]`. 사용량은 `GET /api/runs/{id}/usage`(토큰, 비용 계산값, 역할별·에이전트별)가 이미 화면에 연결되어 있습니다.

## 5. 인증을 켰을 때 프런트엔드가 지켜야 할 것

- 모든 요청은 같은 출처로 보내고 별도 헤더를 붙이지 않습니다. 브라우저가 Basic 자격 증명을 자동으로 붙입니다. `fetch(..., { credentials: "omit" })`처럼 자격 증명을 빼는 호출을 만들지 마세요.
- `/api/healthz`만 인증 없이 열려 있습니다.
- `GET /api/auth/me`는 `enabled: false`를 유지합니다(화면에 로그인 폼이 없기 때문). 보호 여부는 `operator_auth: true` 필드입니다.
- 쓰기 요청(POST/PATCH/DELETE)은 같은 출처 검사도 통과해야 합니다.

## 6. 요청드리는 변경 (우선순위)

1. 원형 버튼 라벨을 "일시정지"로 변경 (표시만).
2. 승인 카드에 "사람만 승인 가능" 표시(§4.5).
3. 지시 상태 배지(§4.1). 현재는 대화 메시지로도 충분히 보이지만 최종 상태가 한눈에 보이지 않습니다.
4. Run 분석에 Coverage(§4.2)와 독립 검증(§4.3) 패널.
