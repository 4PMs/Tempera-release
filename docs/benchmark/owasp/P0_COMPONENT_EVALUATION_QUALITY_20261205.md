# Tempera — Component-level Evaluation & Quality Improvement

## 선별한 방법론

- DSPy: 모듈형 LM 프로그램과 구조화된 signature 중심 개발 방식만 참고. Prompt/모델 최적화 프레임워크는 도입하지 않음.
- Promptfoo: 평가 데이터·설정·실행 결과·비교 지표를 분리하고, 로컬 회귀 평가를 반복 가능한 명령으로 관리하는 방식만 참고.
- Inspect: 평가를 task/input/solver/scorer 단위로 분리하고, 전체 실행과 독립 채점을 구분하는 방식만 참고.
- Semgrep: 일반 규칙을 적용해 특정 Benchmark 정답이 아닌 계약 위반을 찾는 방식만 참고. 제품에 Semgrep 의존성을 추가하지 않음.
- SARIF SDK: 스키마 기반 결과 표현과 원본 결과 보존 원칙만 참고. .NET SDK 전체를 도입하지 않음.

## 실제 제품 변경

`apps/console/backend/runs/finding_view.py`

Finding과 Verification 판정의 연결을 다음 계약으로 보강했다.

1. Finding 제목이 일치하고 CWE가 비어 있거나 동일하면 제목 매칭을 사용한다.
2. 제목이 달라도 CWE가 일치하면 보조 매칭을 사용한다.
3. 제목은 같지만 CWE가 다르면 판정을 연결하지 않고, 같은 CWE의 보조 매칭만 허용한다.

이를 통해 동일 제목·상이 CWE 또는 동일 CWE·상이 제목이 섞인 결과에서 판정과 Finding의 교차 연결을 방지한다. Gateway 증적을 취약점 검증으로 승격하지 않으며, 기존 shadow/post-run 상태 분리는 유지한다.

## 모듈 평가

- Finding view 계약 회귀: 29 passed
- 기존 Finding state/verdict 및 Planner 계약 회귀: 42 passed, 5 skipped
- 저장 Artifact component replay: Iteration 6 28/28, Iteration 7 28/28
- Artifact 구조/Run ID/API/Gateway integrity/evidence digest 검사: 56건 모두 오류 없음
- 현재 view 입력 재처리: 예외 0건
- 모델 호출: 0
- 신규 End-to-End Run: 0
- Tokens/실행 비용: 0

저장된 승인된 비민감 raw Artifact만 사용했으며, 전체 Runtime·44건·미지원 범주·Holdout은 실행하지 않았다.

## 성능 구분

이번 결과는 Finding 연결 품질에 대한 component-level 검증이다. Iteration 6/7의 역사적 End-to-End Recall과 비교 가능한 신규 성능 측정이 아니며, 성능 개선을 주장하지 않는다.

## 남은 한계

- 모델의 탐지 판단 및 run-to-run 변동은 이번 작업에서 측정하지 않았다.
- Gateway 무결성은 관측 경로의 독립성을 보여주지만 취약점 존재나 CWE 정확성을 확정하지 않는다.
- 새 연결 계약의 End-to-End 영향은 다음 승인된 28건 평가에서 별도 이미지·설정·채점 결과로 검증해야 한다.
