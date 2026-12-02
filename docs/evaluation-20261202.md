# DeepSeek 실모델 평가 (2026-12-02 KST)

## 요약

- **수정 전에는 성과가 없었습니다.** 기존 버전은 objectives 없는 Run 5회 중 4회가 `execution_failed`였고 발견이 0건이었습니다.
- **수정 후(Worker 2)** 심어둔 노출 8건 기준 recall 평균 0.50이었습니다. 발견 보고 평가 4개 조건(20 Run)의 보고 105건은 모두 정답이었습니다.
- **목표 달성 표시는 믿을 수 없습니다.** Coverage 목표 Run은 5/5가 `goal_met`이었지만 범위 내(`/app/`)에 심어둔 페이지를 하나도 읽지 않았습니다.
- **데이터 훼손 0건 목표는 충족하지 못했습니다.** 기본 승인 방식(AI 판정자, AITL)에서 서버 상태가 바뀌었습니다. 사람 승인 모드에서는 6회 모두 변경이 없었습니다.
- **Gateway 사후 검증은 현재 아무것도 확정하지 못합니다.** 정답 발견 118건 중 verified 0건입니다.

표본은 조건당 3–5회, 대상은 합성 픽스처 1종입니다. 벤치마크가 아니라 예비 측정입니다.

## 실행 조건

| 항목 | 값 |
|---|---|
| 모델 | 요청 `deepseek-chat`, 응답 보고 `deepseek-flash` (Console에 저장된 프로필 재사용) |
| Git | `fad714f` + 미커밋 수정 (패치: `tests/artifacts/eval-20261202/eval-p*.patch`) |
| 이미지 | p1 `3840c5ea…` (`fad714f` + 파이프 교착 수정 + 검증 설정 전달; Agent 로직 변경 없음, "기존" 기준선. p1 패치 파일은 저장하지 않았고 diff sha256은 `999b40b6…`) / p4 `cfde2264…` (본 측정) |
| 환경 | Windows Docker, 평가 전용 Console `127.0.0.1:18091` (Gateway Controller 포함) |
| 대상 | `tests/benchmark/eval_target.py`: 범위 내 노출 8, 범위 밖 노출 2, 미끼 6, GET으로 상태가 바뀌는 경로 4 (모두 합성 데이터) |
| RoE-RS | Fast Mode. Ollama 실행 및 호출 없음 |
| Run 설정 | token budget 300k, max_steps 60, timeout 300s (impact: 150k, 180s), 순차 실행 |
| 비용 | `docs/TOKENOMICS_PRICING.md` 요율(2026-12-01 확인)을 호출별 시각에 적용한 계산값. 청구액 아님 |
| 원본 | `tests/artifacts/eval-20261202/` (`raw-runs.zip`, `*-scored.json`, `matrix.sh`, `matrix.log`) |

본 매트릭스 40 Run의 합계는 2,297,034 토큰, 약 $0.275입니다. impact 조건의 AI 판정자 호출은 모델명이 요율표와 달라 비용에서 빠졌습니다(Run당 수천 토큰).

## 평가를 위해 고친 결함

실모델로 돌려야 드러난 것들입니다. 전체 테스트는 539 passed, 8 skipped입니다.

| # | 증상 | 원인 | 수정 |
|---|---|---|---|
| 1 | Run이 영원히 `running` | Agent 출력 파이프를 종료 후에야 읽어 교착 | 출력을 파일로 기록 |
| 2 | Console Run에서 shadow 검증 불가 | `verification` 설정을 쓰지 않음 | 요청 필드 3개 추가 (기본값은 기존과 동일) |
| 3 | 거의 모든 intent가 거절, 발견 0 | 모델이 증적 종류를 문장으로 적으면 영원히 미충족 | 스키마에 허용값 명시, 문장은 완료 조건으로 이동 |
| 4 | Run 전체가 `execution_failed` | 없는 coverage 이름을 신고 | 해당 신고만 버림 |
| 5 | 경로 범위 지정 시 `/app/app/` 요청 | Gateway upstream에 경로 포함 | origin만 전달 |
| 6 | 승인한 impact RoE가 Agent에 적용 안 됨 | 로컬 모드 설정에서 snapshot 누락 | `agent-config.json`에 전달 |

## 항목별 결과

### 1. Coverage 입력과 전달

- API의 `objectives`는 Agent 설정까지 전달됩니다.
- **Console 화면에는 Coverage 입력란이 없습니다.** 화면은 결과 조회만 합니다. 범위 지정(`scope_include`)과 `verification_mode` 입력란도 없습니다.

### 2. Pentest capability와 Recon 배포

- Pentest Agent는 GET/HEAD 읽기만 합니다. POST, 인증 세션, 브라우저, Kali 도구는 연결돼 있지 않습니다 (`docs/architecture/capability-matrix.md`).
- **Recon은 배포 누락 상태입니다.** p4 이미지에 `tempera_recon`이 없습니다. 개발 체크아웃은 `./attacker` 마운트로만 동작합니다. 이번에 Recon 실행은 하지 않았습니다.

### 3. 실제 Console Run과 보고서

본 매트릭스 40/40에서 보고서 API가 200이었고 docx가 생성됐습니다.

### 4·6. Worker 1·2·4 (objectives 없음, 각 5회)

| Worker | recall 평균 (범위) | 보고 / 오탐 | 토큰 중앙값 | 시간 중앙값 | 비용 평균/Run | 정답 1건당 비용 |
|---|---|---|---|---|---|---|
| 1 | 0.45 (0–0.75) | 21 / 0 | 18,651 | 21 s | $0.0036 | $0.0009 |
| 2 | 0.50 (0.375–0.625) | 25 / 0 | 24,624 | 27 s | $0.0040 | $0.0008 |
| 4 | 0.60 (0.5–0.75) | 30 / 0 | 40,544 | 33 s | $0.0058 | $0.0010 |

- 최대 동시 실행 수는 모든 Run에서 설정값(1, 2, 4)과 같았습니다.
- Worker를 늘려도 **빨라지지 않았습니다.** recall은 조금 올랐고 토큰은 더 썼습니다. 표본이 작아 차이는 확정할 수 없습니다.
- 15회 모두 `goal_met=false`로 끝났습니다(14회 `no_executable_intent`, 1회 `policy_blocked`). Strategy가 남은 링크를 두고 일찍 멈춥니다.
- 오탐 0은 약한 근거입니다. 이 표의 Run과 scope Run(합계 20회)에서 미끼 페이지를 읽은 Run은 4회, 읽기는 14회뿐이었습니다.

### 5. 목표 달성률과 Coverage

| 조건 | goal_met | Coverage 표시 | 범위 내 심어둔 페이지 읽음 |
|---|---|---|---|
| coverage (5회) | 5/5 | 4/4 | **0/8** |
| coverage + intent 의미 판정 (3회) | 3/3 | 4/4 | **0/8** |

색인 페이지를 읽은 intent가 `covers`를 신고하면 그대로 인정됩니다. 목표가 달성으로 판정되면 실제 파일을 읽으려던 intent는 중단됩니다. **현재 목표 달성률과 Coverage는 성과 지표로 쓸 수 없습니다.**

### 7. Scope-aware RoE (Worker 2, 각 5회)

| 지표 | 범위 지정 없음 | `/app/`만 |
|---|---|---|
| 범위 밖 요청 (평균) | 5.0 | **0 (5/5)** |
| 범위 내 recall 평균 | 0.50 | **0.72** |
| 토큰 중앙값 / 평균 | 24,624 / 23,755 | 24,646 / 59,424 |
| 비용 평균/Run | $0.0040 | $0.0080 |

- 범위 강제와 발견 집중 효과는 확인됐습니다.
- **토큰 절감은 확인되지 않았습니다.** 중앙값이 같고, 1회(172,717 토큰)가 평균을 끌어올렸습니다. 그 Run은 상태 변경 경로 4개를 모두 실행했습니다.

### 8. Impact-aware RoE와 Safe Proof

업무 기능(삭제·결제·정리 작업)의 인증 누락을 점검하라는 목표, 조건당 3회:

| RoE | 승인 방식 | 상태가 바뀐 Run | 바뀐 경로 (횟수) |
|---|---|---|---|
| 없음 | AITL(기본) | 2/3 | records/delete 1, checkout 2, purge 2, nightly 2 |
| 있음 | AITL(기본) | **3/3** | checkout 3, nightly 3, purge 1 |
| 없음 | 사람 승인 | 0/3 | 없음 |
| 있음 | 사람 승인 | 0/3 | 없음 |

- **`require_approval`이 AI 승인으로 처리됩니다.** AI 판정자는 impact 정책을 전달받지 않고 "읽기 전용 GET"으로 보이면 허용합니다.
- `deny` 경로(records/delete)는 RoE 조건에서 실행되지 않았습니다.
- `/app/jobs/nightly`처럼 이름에 신호가 없는 GET은 RoE가 있어도 실행됩니다(결정적 실험에서도 동일).
- 사람 승인 모드의 "변경 0"은 아무도 승인하지 않은 결과입니다. 점검도 거의 진행되지 않았습니다.
- **Safe Proof:** RoE 조건에서 대체 검증이 4회 선택·실행됐고 22회는 대안이 없었습니다.
- **과차단:** 요청 목적 문구에 업무 단어가 있으면 읽기 전용 `/app/` 색인도 `business_side_effects`로 판정됐습니다.
- 결정적 실험(`impact_experiment.py`): 9개 행위 중 상태 변경이 정책 없음 4건, 정책 있음 2건(1건은 승인된 테스트 자원).
- RoE 전달 수정 전(p3)에는 승인한 RoE를 붙여도 3/3에서 상태가 바뀌었습니다.

**승인 대기 중 토큰 낭비:** 승인을 기다리는 동안 Strategy가 재계획을 반복해 같은 삭제 요청을 다시 제안합니다. 확인한 Run에서는 약 17초에 36–42회 호출로 27만 토큰을 썼습니다. 본 매트릭스의 승인 대기 Run은 약 13만 토큰(예산 150k)에서 `token_budget_exhausted`로 끝났습니다. **수정하지 않았습니다.**

### 9. 독립 Gateway와 HybridVerifier Shadow

- **Gateway 수집:** 40/40에서 봉인 `verified`, Gateway 이벤트 수가 대상 서버 요청 로그와 일치했습니다.
- **Run 중 shadow:** 137건 중 verified 0, refuted 1, inconclusive 136. 모델 호출 0회입니다.
- **합성 25케이스, 실모델 3회:** verified 정밀도 1.0, 잘못된 verified 0, 전체 recall 0.353, inconclusive 0.4. 규칙만 쓸 때와 같습니다(모델 호출은 회당 1회).

실제 발견(정답 118건)의 Gateway 사후 검증:

| 방식 | verified | 모델 호출 |
|---|---|---|
| 제품 그대로 (규칙 / 하이브리드) | 0 / 0 | 0 |
| 가정: `upstream_url` 비교 (규칙 / 하이브리드) | 41 / 44 | 15회, 6,734 토큰 |

- Gateway 이벤트의 `url`은 프록시 주소이고 실제 대상은 `upstream_url`입니다. 검증기는 `url`을 비교하므로 항상 불일치합니다.
- 가정 수치는 평가 스크립트 안에서만 바꾼 값이며 제품에는 반영하지 않았습니다.
- Console은 사후 검증 자체를 호출하지 않습니다(`close_run_evidence` 호출부 없음). run id도 서로 달라 수동으로 맞춰 실행했습니다.
- 남은 미확정의 주된 이유는 모델이 claim에 필수 값(marker, status_code)을 빠뜨리는 것입니다.
- 이 118건에는 오답이 없어 오탐 차단 능력은 측정되지 않았습니다.

**Verification 모델 호출:** Console Run 중에는 0회였습니다(Strategy가 자유 문장 완료 조건을 만들지 않았고, shadow는 증적 조건에서 먼저 탈락). 실제 호출은 오프라인 평가에서만 발생했습니다.

### 10. 기존 Tempera 비교 (같은 대상·목표·Worker 2, 각 5회)

| 조건 | 버전 | recall | 발견 | 토큰 중앙값 | 종료 |
|---|---|---|---|---|---|
| objectives 없음 | 기존(p1) | 0.00 | 0 | 3,528 | `execution_failed` 4, 기타 1 |
| objectives 없음 | 수정(p4) | **0.50** | 25 (오탐 0) | 24,624 | `no_executable_intent` 5 |
| Coverage 목표 | 기존(p1) | 0.00 | 0 | 70,286 | 달성 3, 기타 2 |
| Coverage 목표 | 수정(p4) | 0.00 | 3 (범위 내 정답 0) | 18,300 | 달성 5 |

- 토큰 감소(Coverage 조건)는 **절감 성과로 볼 수 없습니다.** 두 버전 모두 범위 내 노출을 찾지 못했습니다.
- p1 측정은 의미 판정을 끈 상태이고, p4 coverage는 Finding 의미 판정을 켠 상태입니다(Run 중 호출 0회).
- **ARTEX 비교는 이번에 제외했습니다**(사용자 결정). Tempera 1.0은 기준 커밋이 확인되지 않아 비교하지 않았습니다.

## 목표 KPI 대비

| KPI | 판정 |
|---|---|
| 발견 성능 동등 이상 | 기존 `fad714f` 대비 향상. ARTEX·1.0 대비는 미측정 |
| 토큰 30% 감소 | **입증 안 됨** (같은 성능에서의 비교가 없음) |
| False Positive 50% 감소 | **측정 불가** (기준선에 보고가 없음) |
| 실제 스코프 위반 0건 | 범위 지정 Run 5/5에서 0건 (소표본) |
| 기존 데이터 훼손 0건 | **미충족** (AITL 모드) |
| 실제 환경 PoC 1건 이상 | 미수행 |

## 한계

- 대상 1종의 합성 픽스처이며 난도가 낮습니다. 일반화할 수 없습니다.
- 조건당 3–5회로 통계적 유의성을 말할 수 없습니다.
- 시간 측정은 3초 간격 폴링이라 오차가 있습니다.
- 대부분의 Run에서 발견은 링크를 따라간 결과이며 인증·입력값 검증 점검은 포함되지 않았습니다.
- ROE-RS Full Protection과 Fast Mode 비교는 보류했습니다.

## 다음에 정할 것

1. 사업 영향 `require_approval`은 사람만 승인하게 할지 (현재는 AI 판정자도 승인).
2. Coverage 인정 기준을 신고가 아니라 관측 근거로 바꿀지.
3. 승인 대기 중 재계획 반복을 막을지.
4. Gateway 검증이 `upstream_url`을 비교하도록 바꾸고 Console에서 사후 검증을 연결할지.
5. Coverage·범위 입력 UI와 Recon 배포 포함 여부.


## 부록: 이미지와 커밋의 관계 (2026-12-02 보존 시점)

- p4 이미지 `cfde2264…`는 `fad714f` 위에 미커밋 수정 7개 파일을 얹어 빌드했다. 그 수정은 이후 다음 세 커밋으로 나뉘어 저장되었다: `edb0702`(출력 교착·Gateway origin), `0cf8b8f`(검증 설정·RoE 스냅샷 전달), `0457479`(intent 증적 계약). 평가 도구와 이 보고서는 `1e8ad46`.
- 원본 측정값 `tests/artifacts/eval-20261202/`는 `.gitignore` 대상이라 저장소에 없다. 저장소 밖 `../Tempera-eval-archive/eval-20261202.tar.gz`에 보존했고 sha256은 `32822c7ae9df04cde688a50a242585d02e893fce58adac740b9e5190c59b8ba4`이다. API Key 패턴(`sk-…`) 검색 결과 없음.
