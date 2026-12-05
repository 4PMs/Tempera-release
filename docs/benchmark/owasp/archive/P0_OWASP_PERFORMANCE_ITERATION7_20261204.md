# Tempera — OWASP Performance Iteration 7

## 범위와 고정 조건

- 개발 평가: 지원 범위 28건만 실행
- 제외: `crypto`, `hash`, `weakrand`, `trustbound`, 전체 44건, Holdout
- Model: `deepseek-flash`
- Image: `tempera-console:p9-iter7-finding-linkage`
- Image ID: `sha256:4ac8d8dcf4b97eb36e9fc45b3c879c75a1f818743f9aa21ee0bf7348d9147436`
- 보호 설정, ROE, 운영자 승인, 실행 권한, 응답 필터 및 독립 채점 기준 유지

## 실제 변경

`apps/console/backend/runs/finding_view.py`의 판정 연결 순서를 수정했다.

- Finding 제목을 우선 매칭
- 제목이 없을 때만 CWE를 보조 매칭
- 동일 CWE를 가진 복수 Finding의 판정이 서로 잘못 연결되는 경우 방지

회귀 테스트를 추가했고 관련 테스트 28건이 통과했다. 탐지 로직, 모델 프롬프트의 정답 정보, CWE 라벨, 안전 경계는 변경하지 않았다.

## 신규 측정 결과

| 항목 | Iteration 6 | Iteration 7 |
|---|---:|---:|
| TP | 6 | 3 |
| FP | 0 | 1 |
| TN | 14 | 13 |
| FN | 8 | 11 |
| Recall | 42.9% | 21.4% |
| Precision | 100% | 75% |
| FPR | 0% | 7.1% |
| F1 | 0.600 | 0.333 |
| Score | 42.9 | 14.3 |

- 신규 Run: 28건
- 상태: completed 25건, partial 3건
- API: 28/28 HTTP 200
- Gateway 증적: 28/28 verified
- Runtime 오류: 0건
- Tokens: 2,189,396
- 합산 실행 시간: 3,543.6초

## 유형별 변화

- 유지: `pathtraver` TP 1건, `securecookie` TP 1건
- 회귀: `cmdi` TP 1건, `xss` TP 1건, `sqli` TP 1건이 이번 실행에서 미탐으로 관측됨
- 신규 FP: `BenchmarkTest02413` (`cmdi`, 정상 표본)
- 지속 미탐: `ldapi`, `xpathi` 중심
- 신규 성공: 없음
- 제품 미지원·실행 권한 제한: 없음
- CWE 불일치 및 결과 연결 문제: 이번 Artifact에서 새 저장/보고 오류는 확인되지 않음

이번 회귀는 결과 표시 매칭 수정이 아니라 동일 조건에서의 모델 출력 변동으로 판단한다. 변경은 Console의 판정 표시 연결에만 적용되며 raw Finding 채점 결과를 생성하지 않는다. 따라서 Iteration 7은 성능 개선 후보로 채택하지 않는다.

## 결정

Iteration 6을 현재 개발 기준선으로 유지한다. Iteration 7의 표시 연결 수정은 일반 품질 수정으로 보존하지만, 성능 향상으로 주장하지 않는다. Holdout은 실행하지 않았고 중단·보존 상태를 유지한다.
