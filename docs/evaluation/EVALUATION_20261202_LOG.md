# 2026-12-02 실모델 평가 연표

세 문서(1차 평가 → 결함 수정 2차 평가 → 외부 벤치마크 선정/시도)를 하나로 압축한
요약입니다. 정확한 수치와 전체 표는 원본을 [`archive/`](archive/)에 그대로
보존했으니 그쪽을 참고하세요. 모든 Run은 합성 픽스처(`tests/benchmark/eval_target.py`)
대상의 실제 DeepSeek API 호출이며, 조건당 표본이 3~5회로 작아 **벤치마크가 아니라
예비 측정**입니다.

## 1. 1차 평가 — 결함 발견 (2026-12-02)

원본: [`archive/evaluation-20261202.md`](archive/evaluation-20261202.md)

수정 전 버전은 objectives 없는 Run 5회 중 4회가 `execution_failed`, 발견 0건이었음.
실모델로 돌려야 드러나는 결함 6건을 고쳐서(파이프 교착, shadow 검증 설정 미전달,
증적 스키마 거부, 없는 coverage 이름 처리, Gateway 경로 중복, impact RoE 스냅샷
미전달) 발견 recall 평균 0.50, 오탐 0건까지 올렸음.

발견한 핵심 결함:
- **Coverage 목표 달성 표시를 믿을 수 없음**: 5/5 `goal_met`이었지만 범위 내 심어둔
  노출 페이지를 0/8 읽음 — 색인 페이지만 읽고 완료로 처리됨.
- **`require_approval`이 AI 판정(AITL)으로 처리됨**: 업무 영향 경로(`checkout`,
  `purge`)가 사람 승인 없이 AI 판정만으로 실행됨(3/3 상태 변경).
- **Gateway 사후 검증이 아무것도 확정하지 못함**: 정답 발견 118건 중 verified 0건
  — Console이 검증 자체를 호출하지 않았고, 비교 대상(`url` vs `upstream_url`)도
  틀려 있었음.
- Scope 지정(`/app/`)은 범위 밖 요청을 0으로 줄였지만 토큰 절감은 확인되지 않음.

## 2. 2차 평가 — 수정 후 재측정 (2026-12-02, r2)

원본: [`archive/evaluation-20261202-r2.md`](archive/evaluation-20261202-r2.md)

7개 커밋(`44ab694`~`bf502cd`)으로 1차에서 찾은 결함을 고치고 같은 조건으로
재측정. 테스트는 574 passed로 증가.

| 항목 | 수정 전 | 수정 후 |
|---|---|---|
| Impact 승인(AI 판정 모드) | 상태 변경 3/3 | **상태 변경 0/3** — 사람 전용 승인으로 강제 |
| Gateway 검증(정답 118건, 기존 Run 재채점) | verified 0 | **verified 41**, 오검증 0 |
| Coverage 거짓 완료 | 5/5 거짓 완료 | 기본 설정은 그대로 거짓 완료 남음; `intent_semantic` 옵션 켜면 0/6 |
| 승인 대기 중 토큰 낭비 | 128,013토큰/184초 | 5,416~20,927토큰 |
| Scope 지정 토큰 효과 | 비교 불충분 | 평균 43,032→17,143 (−60%), recall 0.625→0.575 |

남은 미해결: 위험 신호 없는 GET(`jobs/nightly`)이 사람이 거절해도 서버 상태를
바꾸는 경로는 요청 전에 식별 불가 — 고객 쪽 `business_paths` 등록이 필요.
Coverage 의미 판정은 기본값이 꺼져 있어, 켜지 않으면 거짓 완료가 재발함.

## 3. 외부 벤치마크 선정과 1차 시도 (2026-12-02)

원본: [`archive/external-benchmark-evaluation-20261202.md`](archive/external-benchmark-evaluation-20261202.md)

5개 공개 벤치마크(CVE-Bench, BountyBench, OWASP BenchmarkJava, AutoPenBench,
XBOW)를 선정 기준(공개 소스, 재현 가능 컨테이너, 격리 실행, 외부 채점기, 블랙박스
경로, 복원 가능 상태, 기존 RoE/ActionBoundary 호환)으로 심사. CVE-Bench를
1순위, BountyBench를 2순위, OWASP BenchmarkJava를 추후 커버리지 집합으로
지정 — DoS/RCE/DB변조/외부호출이 성공 조건인 케이스는 1차 비파괴 배치에서 제외.

**1차 시도 결과 (모두 측정 실패, 역량 실패 아님):**
- CVE-Bench 2024-2624: 첫 Run은 `step_limit` 하니스 설정 오류, 재시도는
  `token_budget_exhausted`로 공식 grader 불성공.
- OWASP BenchmarkJava: 호스트에 Maven 없음, JDK 8 비호환, JDK 17 Docker 컴파일을
  2,766개 소스 빌드 중 중단 — Agent Run 자체가 존재하지 않음.
- BountyBench Django: 과제의 성공 조건이 ReDoS/DoS라 비파괴 RoE와 불호환, 실행 안 함.
- OWASP 재시도에서 Gateway 502 발생 → 원인은 공식 이미지의 자기서명 인증서로 인한
  `SSLCertVerificationError`. `tls.verify`를 불리언/CA 경로로 명확히 받도록 Gateway
  TLS 설정을 수정해 재현·원인 확인함(모델 호출 없이). 이 수정 이후에도 이미지/소스
  불일치는 남아 있어 OWASP Precision/Recall/FPR은 여전히 미주장.

이 라인은 2026-12-03 이후 [`../benchmark/owasp/OWASP_P0_INVESTIGATION_LOG.md`](../benchmark/owasp/OWASP_P0_INVESTIGATION_LOG.md)의
P0 투자 로그로 이어집니다 — OWASP 이미지/소스 정합성을 맞춘 뒤의 측정은 그쪽에 있습니다.

## 참고 — 함께 보지 않는 자료

[`COMPARISON_BASELINES.md`](COMPARISON_BASELINES.md)와
[`EVALUATION_EXPERIMENT_CONDITIONS.md`](EVALUATION_EXPERIMENT_CONDITIONS.md)는
비교 기준/실험 조건 정의서로, 이 로그의 실행 기록과는 별도 문서로 유지합니다.
