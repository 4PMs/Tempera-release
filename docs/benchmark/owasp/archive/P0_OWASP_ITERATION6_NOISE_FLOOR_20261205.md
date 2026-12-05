# Tempera — Iteration 6 Noise Floor Measurement

## 실행 상태

반복 측정은 시작하지 않았다. 새 Run, 모델 호출, Holdout 실행, 코드 변경은 0건이다.

기존 Iteration 6 기록은 보존한다.

- 기존 기준 Run: 지원 범위 28건
- 기존 결과: TP=6, FP=0, TN=14, FN=8
- 기존 Tokens: 1,696,887
- 기존 실행 시간: 2,646.1초

## 실행 차단 원인

Docker Desktop 재시작 후 원래 `tempera-console:p9-iter6-evidence-ladder` 이미지가 로컬 엔진에서 사라져 있었다.

- 원본으로 기록된 Image ID: `sha256:56fd0db52664bb7b5317d23c32791465bdfd9eb5022b4d22fd6f18db83606aca`
- Git HEAD를 사용한 기능상 재구성 이미지: `sha256:a28edaf51ed0e0143852074e988f3f8e0d2f3d73fa839499d4a0e929d8e2590d`

재구성 이미지는 원본 Image ID와 다르므로 Iteration 6 원본 이미지로 가장하지 않고 실행하지 않았다. 현재 실행 비용은 Tokens 0, 신규 Run 0건이다.

## 필요한 운영자 조치

원본 Iteration 6 이미지를 Docker image archive 또는 승인된 registry에서 복구한 뒤 다음 ID를 확인해야 한다.

`sha256:56fd0db52664bb7b5317d23c32791465bdfd9eb5022b4d22fd6f18db83606aca`

복구 후 동일한 28건을 독립 3회 추가 실행하여 총 n=4를 구성한다. 그 전까지 평균·표준편차·범위·flip 빈도·유의 차이 기준은 산출하지 않는다.

Iteration 6/7 결과와 Cross-Replay 문서는 수정하지 않았다.
