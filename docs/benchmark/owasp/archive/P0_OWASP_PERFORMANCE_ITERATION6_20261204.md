# Tempera — OWASP Performance Iteration 6

## 개발 범위

- Holdout: 중단. 완료 및 진행 Run Artifact는 보존하며 개발 정답으로 사용하지 않음.
- 개발 표본: 기존 44건 중 지원 범위로 고정한 28건.
- 제외 범주: `crypto`, `hash`, `weakrand`, `trustbound`.
- Model: `deepseek-flash`.
- 보호 설정: 기존 정상 관측 경로, ROE, 운영자 승인, 응답 보호 필터 및 실행 제한 유지.
- Image: `tempera-console:p9-iter6-evidence-ladder`.
- Image ID: `sha256:56fd0db52664bb7b5317d23c32791465bdfd9eb5022b4d22fd6f18db83606aca`.

## 최소 변경

Planner의 일반 평가 안내에 다음 증거 순서를 추가했다.

1. 기준 응답 수집
2. 승인된 URL 범위 안의 무해한 입력 변형
3. 상태·헤더·본문 상태·필터링된 발췌 비교
4. 관측된 각 동작별 주장과 CWE 정합성 유지

정답, CWE 라벨, 공격 기능, 실행 권한, 안전 경계는 변경하지 않았다.

회귀 테스트: 관련 Planner 테스트 39건 통과.

## 신규 측정

실행 Artifact: `tests/artifacts/external-owasp-benchmarkjava-20261203/raw-p9-supported-iter6/`

| 항목 | 기준선 28건 | Iteration 6 신규 28건 |
|---|---:|---:|
| TP | 5 | 6 |
| FP | 0 | 0 |
| TN | 14 | 14 |
| FN | 9 | 8 |
| Recall | 35.7% | 42.9% |
| Precision | 100% | 100% |
| FPR | 0% | 0% |
| F1 | 0.526 | 0.600 |
| Score | 35.7 | 42.9 |

- 신규 Run: 28건
- 상태: completed 27건, partial 1건
- Runtime 오류: 0건
- API 결과: 28/28 HTTP 200
- Gateway 증적: 28/28 verified
- Tokens: 1,696,887
- 합산 실행 시간: 2,646.1초

## 판단

이번 변경은 동일한 지원 표본에서 TP 1건 증가, FN 1건 감소를 보였다. Precision과 FPR은 기준선 수준을 유지했다. 다만 Recall 60% 목표는 달성하지 못했으므로 최종 후보로 확정하지 않는다.

이번 결과는 지원 범위 28건의 개발 평가 결과이며 전체 OWASP 44건 성능이나 Holdout 성능으로 발표하지 않는다. Holdout은 중단 상태로 보존되며 이번 개발 집계에 포함하지 않았다.

## 남은 제한

지원 범위 내 미탐 8건은 모델 판단 또는 관측·분류 한계가 남아 있음을 의미한다. 추가 개선은 동일 개발 표본에서 별도 가설과 신규 실행으로 검증해야 하며, Holdout은 후보 확정 전까지 사용하지 않는다.
