# 프런트엔드 변경 매트릭스 (기존 화면 수정 기준)

작성 근거: 실행 중인 Console(`tempera-console:20261202.2-steer`)을 Chrome(1440×900)으로 열어 직접 본 화면, `apps/console/frontend/extensions/*.js`, `/api/runs/{id}/…` 실제 응답.
"화면 확인"은 직접 본 것, "코드 확인"은 소스나 API만 읽은 것입니다.

## 0. 먼저 바로잡을 전제 두 가지

1. **프런트엔드는 "번들 + 확장 스크립트" 구조입니다.** `apps/console/frontend/index.html`은 컴파일된 번들(원본 없음) 뒤에 `extensions/*.js` 21개를 `defer`로 로드합니다. ROE-RS 마스킹 모드, LLM 페이지, 실행 구성 패널이 모두 이 방식으로 들어갔습니다. 원본이 없어도 **유지보수 가능한 원본 모듈을 쓸 수 있는 기존 통로**이므로, 이번 수정은 이 통로로 합니다. 번들은 고치지 않고, 새 프레임워크도 들이지 않습니다.
2. **이전 명세 `docs/frontend-integration-spec.md` §4는 틀린 부분이 있습니다.** 번들만 검색해서 "Coverage, 독립 검증 화면이 없다"고 썼지만, `extensions/run-orchestration.js`가 Worker, Intent, Coverage, Scheduler 근거, 역할별 토큰, 종료 사유를 이미 그립니다. 없는 것은 지시 상태, Finding 독립 검증(`finding-verification`), Gateway 증적, human-only 표시, Impact 정책입니다.

## 1. 실제 메뉴와 요청한 페이지 이름의 대응

이름은 그대로 두고, 아래처럼 대응합니다.

| 요청한 페이지 | 실제 위치 (사이드바 → 경로) | 화면 확인 |
|---|---|---|
| Overview | 개요 → `/` | 확인 |
| Pentesting (Live Run) | Run 실행 → 팬테스팅 `/start`(새 Run), Run 선택 시 `/runs/{id}/live` | 확인 |
| RoE 설정 | 환경 선택 → RoE 설정 `/roe` | 확인 |
| 취약점 (Findings) | Run 분석 → 취약점 항목 `/findings`, Run별은 `/analysis/{id}` 의 "취약점 항목" 탭 | 목록 확인, 상세 미확인 |
| Assets | 환경 선택 → 자산 목록 `/environments`, 자산 그래프 | 캡처만 함(미검토) |
| Reports | Run별 "리포트" 탭, `GET /api/runs/{id}/report`, `/report/export.docx` | 코드 확인 |
| Settings | LLM `/system/llm`, 사용자 메뉴 | 캡처만 함(미검토) |

## 2. 화면별 매트릭스

범례: 유지 / 수정 / 추가 / 삭제·대체. 모든 값은 아래 API에서 읽습니다.

### 2.1 Pentesting — 새 Run (`/start`)

| 요소 | 현재 | 판정 | 연결 API |
|---|---|---|---|
| ROE-RS Masking Mode 선택(Full / Fast / Benchmark) | 있음, 화면 확인. 영어 문구 | 유지. 한글 문구만 정리 | `POST /api/runs/batch` 의 `roe_rs_masking_mode` |
| 대상, 로그인 프로필, 시나리오 선택, 우측 요약, 시작 | 있음 | 유지 | 기존 |
| 시작 요약의 "시작 불가 / 확인 필요" | 있음 | 유지 | 기존 |
| 모델, 토큰 예산, Worker 수 | 요약에 `20,000 토큰 · 120초` 표시. Worker 수 설정은 미확인 | 코드 확인 후 결정 | `GET /api/runs/{id}/orchestration` 의 `worker_count` |
| no_signal 정책 | 없음 | **추가하지 않음.** 정책은 RoE 한 곳에서만 관리(§2.2) | — |

### 2.2 RoE 설정 (`/roe`)

| 요소 | 현재 | 판정 | 연결 API |
|---|---|---|---|
| RoE 목록, 템플릿 탭, 새 RoE | 있음, 화면 확인 | 유지 | `/api/roe/*` |
| 허용·승인·금지 개수 열 | 있음(`7·5·3`) | 유지 | 기존 |
| **Impact-aware 정책** (`data_integrity`, `service_availability`, `sensitive_data`, `business_side_effects`, `residual_changes`, `system_changes`, `unknown`, `no_signal`: 각각 allow / deny / require_approval) | **번들과 확장 어디에도 없음.** 백엔드는 지원(`roe/contract.py`) | **추가** — RoE 상세의 기존 정책 구성 영역에 한 블록 | 컴파일된 RoE의 `impact_policy` |
| 승인된 테스트 리소스, Safe Proof(`approved_test_resources`, `safe_proof`) | 없음. 백엔드는 지원 | **추가**(같은 블록) | `impact_policy` |
| Human-only 승인 | `require_approval`은 항상 사람만 결정 | 설명 문구 한 줄. 별도 설정 없음 | `approval_requested.approver == "human_only"` |
| Scope-aware | 대상/제외/금지 개수로 이미 표현 | 유지 | 기존 |

RoE를 저장하는 API가 `impact_policy`를 받는지는 코드로 확인하기 전까지 "추가"를 확정하지 않습니다.

### 2.3 Pentesting — Live Run (`/runs/{id}/live`)

| 요소 | 현재 | 판정 | 연결 API |
|---|---|---|---|
| 채팅, 단계 카드, 브라우저/단계/도구호출/분류/아티팩트/로그/보고서 탭 | 있음, 화면 확인 | 유지 | 기존 |
| 지시 입력창 | 있음 | 유지 | `POST /api/runs/{id}/prompts` |
| 지시 상태(접수·Strategy 전달·반영·거부·실패) | 대화 메시지로만 보임 | **수정** — 지시 말풍선에 상태 배지 | `GET /api/runs/{id}/instructions` |
| 원형 **중단 (Esc)** 버튼 | 라벨은 중단, 동작은 일시정지 | **수정** — 라벨을 "일시정지"로 | `POST …/pause` |
| 재개, Run 종료 + 확인 | 있음 | 유지 | `…/resume`, `…/stop` |
| 승인 카드 | 한 번 승인 / 거부 있음 | **수정** — 사람만 승인 가능 표시, AI 권고는 "참고 의견"으로 구분 | `GET …/control`, `approval_requested`(`approver`, `reason`) |
| 자동 승인 스위치("자동 승인 꺼짐") | 있음 | 유지. human-only 사유의 승인은 이 스위치로 넘어가지 않음을 문구로 | `…/aitl` |
| Worker 상태, 현재 Intent, Objective Coverage, Scheduler 근거 | 실행 구성 패널은 `/analysis/{id}/flow`에만 있고 **Live 화면에는 없음** | **수정** — 같은 패널 데이터를 Live에서도 접어서 제공(새 패널 만들지 않고 기존 모듈 재사용) | `GET …/orchestration` |
| 역할별 Usage, 토큰 예산과 종료 사유 | 패널에 있음(토큰, 종료 사유). 예약 차단 사유는 코드 문자열 | 수정 | `…/usage`, `orchestration.termination` |
| 완료 / 부분 완료 / 차단 / 정체 / 실패 상태 | 종료 사유 문장으로만 | 수정 — 한 줄 상태 배지 | `orchestration.termination` |

### 2.4 Run 분석 > 실행 구성 패널 (`/analysis/{id}/flow`) — 기존 결함

화면 확인에서 확인한 문제입니다.

| 문제 | 판정 |
|---|---|
| 패널이 페이지 헤더와 탭 줄 위에 겹쳐서 그려짐("실행 구성"이 Run ID와 탭 위에 덮임) | **수정**(마운트 위치) |
| `observation_unavailable`, `superseded_by_steer` 등 내부 코드가 그대로 보임 | **수정**(`REASON` 사전에 추가) |
| "Workers call tools, not a model…" 영어 안내가 섞임 | **수정**(백엔드 문구 또는 화면에서 한글화) |
| 표 6개가 한 번에 펼쳐져 있음 | **수정** — 요약 먼저, 나머지는 펼쳐보기 |

### 2.5 취약점 (`/findings`, `/analysis/{id}` 취약점 항목 탭)

| 요소 | 현재 | 판정 | 연결 API |
|---|---|---|---|
| 목록 열: CWE, 상태, CVSS, 도달, 마지막 도달, 시나리오, 심각도 필터, 내보내기 | 있음(현재 데이터 0건이라 빈 표만 확인) | **유지(삭제 없음)** | 기존 |
| 상세: Severity, CWE, CVSS, Description, Remediation | 상세는 미확인 | 코드 확인 후 유지 | 기존 |
| Verification Status (verified / 증적 부족 / 모순 / 반박) | 없음 | **추가** — 위험도와 별개 열 | `GET …/finding-verification` 의 `findings[].verification_state` |
| Agent Claim vs 독립 Gateway 증적 | 없음 | **추가**(상세에서 두 칸으로 구분) | `findings[].verdict.evidence_provenance`, `gateway-evidence` |
| Evidence Integrity | 없음 | **추가** | `gateway-evidence.integrity`, `post_run.independent_evidence` |
| Verification Reason, 증적 부족 사유 | 없음 | **추가** | `verdict.reasons` |
| Safe Proof 적용 여부 | 없음 | **추가**(코드 확인 필요: 어느 필드인지) | `finding-verification` / `orchestration.resources` |

규칙: `counts_as_confirmed`는 항상 false이므로 검증 결과가 없거나 부족하면 "Verified"라고 쓰지 않고 "독립 검증 안 됨"으로 표시합니다.

### 2.6 Overview, Assets, Reports, Settings

| 페이지 | 판정 |
|---|---|
| 개요 | 유지. 표시 중인 KPI가 `/api/runs`와 맞는지 값만 대조 |
| 자산 목록/그래프 | 유지. Recon 결과(자산 그래프)가 실제 데이터인지만 대조 |
| 리포트 | 유지. 보고서 안에 독립 검증 결과가 반영되는지 확인(백엔드 `report`) |
| LLM(설정) | 유지. 모델, 토큰 예산 값이 `llm-page.js`로 저장·조회되는지만 대조 |

## 3. 작업 순서

1. 기존 결함: 실행 구성 패널 겹침, 내부 코드 한글화(§2.4)
2. 원형 버튼 라벨, 승인 카드 human-only 표시(§2.3)
3. 지시 상태 배지(§2.3)
4. 취약점의 검증 상태 열과 상세(§2.5)
5. RoE Impact 정책 블록(§2.2). 저장 API 확인 후
6. Live 화면의 실행 구성 요약(§2.3)

각 단계는 변경 전/후 화면을 같은 Run으로 찍어 비교하고, 값은 실제 API 응답만 씁니다. 확장은 `extensions/`에 새 파일 또는 기존 파일 수정으로 하고, `index.html`의 버전 쿼리와 `frontend.sha256`을 같이 갱신합니다.

## 4. 아직 확인하지 못한 것

- 취약점 상세 화면과 자산, LLM 화면은 코드와 캡처만 했고 내용은 검토하지 않았습니다.
- 현재 Console의 Run 데이터에는 Finding이 0건이라 취약점 화면의 "있는 상태"를 아직 못 봤습니다. 검증 상태 열은 Finding이 있는 Run으로 확인해야 합니다.
- 실행 중인 Run의 Live 화면에서 일시정지·승인 카드를 보는 것은, 실행 중인 다른 세션의 Run을 건드리지 않도록 새 Run을 만들어서 해야 합니다.

## 5. 진행 상태 (2026-12-02, 갱신)

| 항목 | 상태 | 커밋 |
|---|---|---|
| Agent가 제어 토큰으로 운영자 세션을 얻는 경로 차단(`/proc` 보호), 모든 쓰기 API를 세션 뒤로, fail-closed | 완료. 실제 컨테이너에서 확인 | `2326810`, `91b78e7` |
| 실행 구성 패널 겹침, 내부 코드 한글화, 정보 밀도, 요청 폭주 수정 | 완료. 변경 전후 화면 비교 | `f3c4c06`, `95d4c28` |
| Live 요약(Worker, 현재 Intent, Coverage, 토큰/예산, 지시 상태와 거부 사유) | 완료. **완료된 Run에서만 확인**, 실행 중 상태는 미확인 | `f3c4c06` |
| 원형 버튼과 안내 문구 "일시정지" | 코드 완료. **실행 중인 Run에서 DOM 확인은 못 함** | `f3c4c06` |
| 승인 카드: 결정 주체 라벨 오류 수정("사람"이 "시스템"으로 표시됨), 사람만 승인 표시, AI 권고 구분 | 완료. 실제 승인 이벤트가 있는 Run과 시험 이벤트로 확인 | `844ca1f` |
| RoE Impact 정책(저장 API, 계약 검증, 승인 스냅샷) | 완료. 서버 테스트 8개 | `a84e2e8` |
| RoE Impact 정책 카드 | 완료. 브라우저에서 생성, 저장, 재접속, 승인(읽기 전용), 새 버전 확인. **실제 Run의 Effective RoE 적용은 설정 수준에서만 확인** | `7a1d588` |
| Run 분석의 독립 검증 패널(Agent 보고와 Gateway 독립 증적 구분) | 완료. 상태 4가지를 시험용 Fixture로 확인 | `95d4c28` |
| 취약점 목록(`/findings`) 열 추가, Overview/Reports 집계 일관성 | 미착수 | — |

### 알게 된 사실
- 집행되는 Impact 범주는 데이터 무결성, 업무 부작용, 민감 데이터 3개뿐입니다. 서비스 가용성, 잔여 변경, 시스템 변경은 계약이 받지만 Agent가 집행하지 않아(`unsupported_categories`) 화면에서 설정으로 제공하지 않고 그렇다고 알립니다.
- "이 Run이 증명했습니다"는 Agent의 보고를 검토에서 수락했다(`review.status accepted`, AI 자동 검토 포함)는 뜻이고 Gateway 독립 검증과 별개입니다. 문구는 바꾸지 않았고, 독립 검증 패널에 이 차이를 적었습니다.
- 모든 페이지의 `POST /api/translate`는 405입니다. UI 언어를 영어로 바꿨을 때 번역을 요청하는 호출이라 한국어(기본)에서는 영향이 없습니다. 서버에 라우트가 없습니다.
- 일시정지 중에 종료한 Run은 `summary`가 `stopped`인데 스케줄러의 `termination`은 `paused / operator_paused`로 남습니다. 화면은 `/control`의 `status`를 우선합니다.
- `max_steps`: 보내지 않으면 적응형이고 1000단계는 비상 안전 천장입니다. 새 Run 화면은 "표준 · 기본 단계"로 표시해 숫자를 보내지 않는 것으로 보이지만, **요청 본문은 확인하지 못했습니다**(시작 버튼이 비활성인 이유를 화면에서 읽어 내지 못함).
- 점검 목적은 새 Run 화면의 "시나리오 선택"과 "직접 지정"으로 이미 고를 수 있습니다.

### 실제 DeepSeek Run이 필요한 검증 체크리스트(미검증)
- [ ] 실행 중 상태에서 일시정지 라벨과 Live 요약 표시
- [ ] 실제 Pause / Resume / Stop 동작과 상태 전환
- [ ] Steer 반영과 거부(예: 정책 변경 시도)의 실제 표시
- [ ] 사람만 승인 카드가 대기 중일 때의 버튼 동작
- [ ] 저장한 Impact 정책이 실제 Run의 승인·차단에 적용되는지
- [ ] 신규 Finding의 독립 Gateway 검증과 보고서
- [ ] 새 Run 시작 요청의 `max_steps` 전송 여부
