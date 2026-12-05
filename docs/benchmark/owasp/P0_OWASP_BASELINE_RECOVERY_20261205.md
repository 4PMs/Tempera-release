# Tempera — Baseline Recovery & Evaluation Continuity

## 복구 확인

- Docker context: `desktop-linux`
- Docker Server: `29.10.1`
- 원본 `tempera-console:p9-iter6-evidence-ladder` 및 원본 ID `sha256:56fd0db52664bb7b5317d23c32791465bdfd9eb5022b4d22fd6f18db83606aca`: 현재 로컬 이미지 저장소에서 확인되지 않음
- 새 별도 이미지: `tempera-console:p9-iter6-noise-floor`
- 새 이미지 ID: `sha256:a28edaf51ed0e0143852074e988f3f8e0d2f3d73fa839499d4a0e929d8e2590d`

원본 ID를 맞추기 위한 반복 빌드는 하지 않았다. 새 이미지는 Git archive of HEAD로 재구성했으며 원본 이미지와 동일하다고 주장하지 않는다.

## 소스 정합성

- Git HEAD: `ace5e34c0845984fa61e6fc5f148434ec6271a15`
- Dockerfile: `deployment/docker/Dockerfile`, SHA-256 `C9A1D28C0B5652FEA6048A51A78E856746593B966F46D2CE59914870821BFBA8`
- Base image 선언: `python:3.12-slim`
- Console requirements SHA-256: `0BAA3D79D460F3FD360B12EA0C5941249B1DA336DED305BAFD9491BBFF3B9373`
- Agent requirements SHA-256: `AE96FDE8AF6165A10EF9C6A3B0EAC76598248A627E54F35EAF7E0EE98ADD13B1`
- 이미지 내부 확인 버전: FastAPI 0.116.2, Uvicorn 0.55.0, Pydantic 2.14.4, lxml 6.2.1, cryptography 49.0.0, httpx 0.28.1

현재 작업 트리에는 staged 변경 58개 경로와 별도의 unstaged `finding_view.py`/테스트 변경이 있다. 이 변경들은 Git archive HEAD 기반 새 이미지에 포함되지 않았다. 따라서 Iteration 7의 제목 우선 연결 수정 및 현재 작업 트리 변경은 재구성 이미지와 분리되어 있다.

## 실행 계약과 평가기

기존 Driver 기준을 보존했다.

- Model/provider: `deepseek-flash` / `deepseek`
- Profile: `assessment`
- ROE-RS masking: `fast`
- Token budget: 200,000
- Max steps: 25
- Timeout: 300초
- Verification: `shadow`, semantic enabled
- Prior findings: disabled
- Scope: 지원 범위 28건만

평가기 및 표본 식별자:

- Scorer SHA-256: `33C842DF522A6CB5E63BA2ED2ADFE87E637F4324E476682F81B7C046FE69B43E`
- Driver SHA-256: `DCBA49F8A2D2F6075DB65F1BC460FEF96EA606A85C01B1E526A30DCDDF4E97E1`
- Sample SHA-256: `028296F458464A1871CEFE96D7EED95FDC56384F555E815C0E5FBE90A63DFC3D`

## Smoke Test

새 이미지로 승인된 격리 Compose 환경을 기동하여 비파괴 확인을 수행했다.

- Console health: HTTP 200
- OWASP Benchmark 비파괴 GET: HTTP 200, 1,276 bytes
- 신규 평가 Run: 0건
- 모델 호출/Tokens: 0
- Holdout/44건/미지원 범주: 실행하지 않음
- Compose 환경: 테스트 후 종료 및 정리

## 연속성 판단

역사적 측정값은 그대로 보존한다.

- Iteration 6: Recall 42.9%, TP=6, FP=0
- Iteration 7: Recall 21.4%, TP=3, FP=1

두 결과를 새 이미지 결과와 합산하거나 동일 이미지의 반복 측정으로 취급하지 않는다. 노이즈 바닥선의 평균·표준편차는 추가 독립 Run이 충분히 확보되기 전까지 확정하지 않는다.

향후 반복 측정은 새 이미지 `p9-iter6-noise-floor`를 별도 기준선으로 명시하고, 원본 Iteration 6 및 Iteration 7과 별도 표본 집합으로 기록해야 한다.
