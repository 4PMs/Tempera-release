# Tempera — Iteration 6/7 Linkage Logic Cross-Replay

## 범위

- 대상: 저장된 지원 범위 28건의 Iteration 6/7 raw Artifact
- 입력: 각 Run의 `report.json` 및 `finding-verification.json`
- 재실행: 없음
- 모델 호출: 없음
- 코드 변경: 없음
- Holdout: 실행하지 않음

## 교차 적용한 연결 로직

- 구 로직: Finding의 CWE와 검증 결과의 CWE만 비교하여 첫 일치 판정을 연결
- 신 로직: Finding 제목을 먼저 정확히 비교하고, 제목 일치가 없을 때만 CWE를 보조 키로 사용

두 로직 모두 저장된 `customer_sources.weaknesses`와 shadow `finding-verification.findings`를 메모리에서만 연결했다. 채점 분모와 CWE 별칭은 기존 독립 채점기와 동일하게 유지했다.

## 네 가지 조합

| Raw | 연결 로직 | TP | FP | TN | FN | Recall | Precision | FPR | F1 | Score |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Iteration 6 | 구 로직 | 6 | 0 | 14 | 8 | 42.9% | 100% | 0% | 0.600 | 42.9 |
| Iteration 6 | 신 로직 | 6 | 0 | 14 | 8 | 42.9% | 100% | 0% | 0.600 | 42.9 |
| Iteration 7 | 구 로직 | 3 | 1 | 13 | 11 | 21.4% | 75% | 7.1% | 0.333 | 14.3 |
| Iteration 7 | 신 로직 | 3 | 1 | 13 | 11 | 21.4% | 75% | 7.1% | 0.333 | 14.3 |

## 판단

- Iteration 7 raw × 구 로직은 Iteration 6의 TP=6/FP=0을 복원하지 못했다.
- Iteration 6 raw × 신 로직은 기준선 수치를 변경하지 않았다.
- 각 Raw 세트에서 구·신 로직 간 TP/FP/TN/FN 변화가 0건이었다.

따라서 Iteration 7의 TP 감소와 FP 증가는 저장된 모델 출력·판정 결과의 Run 간 변동으로 설명되며, 제목 우선 연결 로직 변경의 집계 영향으로 보이지 않는다.

## 권고

Iteration 6의 개발 기준선(TP=6, FP=0, TN=14, FN=8)을 그대로 유지한다. 신 연결 로직으로 기준선을 교체하거나 재계산할 필요는 없다. Iteration 7은 별도 신규 실행 결과로 보존하고, 결과 연결 품질 수정은 성능 변화와 분리해 유지할 수 있다.
