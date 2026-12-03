# Tempera OSS Security Research & Responsible Disclosure

이 디렉터리는 벤치마크(`tests/benchmark/`) 및 ARTEX 비교와 **별도로**, 실제 오픈소스 소프트웨어(OSS)를 대상으로 책임 있는 보안 연구와 비공개 제보를 수행하기 위한 운영 기준·환경·검증 문서를 보관한다.

## 목적과 원칙

- **목표**: 검증되지 않은 AI 생성 취약점 보고서가 아니라, 연구자가 소스 코드와 로컬 재현 환경에서 직접 확인한 **유효한 신규 취약점 후보**와 **책임 있는 비공개 제보**를 준비한다.
- **대상 선정 기준**: "취약해 보이는 프로젝트"를 선별하지 않고, 명시적 보안 연구 허용·비공개 신고 채널(PVR)·Docker 로컬 설치·최신 지원 버전·합성 데이터 가능·AI 보조 연구 정책·권한/보안 문서 등 7개 공식 조건을 모두 만족하는 프로젝트를 선정한다.
- **실행 경로 및 보안 경계 유지**:
  - 기존 Tempera Docker 실행 경로([compose.yaml](../../compose.yaml), [deployment/docker/compose.yaml](../../deployment/docker/compose.yaml))를 변경하지 않는다.
  - 기존 RoE 계약([contract.py](../../apps/console/backend/roe/contract.py)) 및 `ActionBoundary`([action_boundary.py](../../packages/tempera-agent/src/tempera/agent/action_boundary.py))를 변경하거나 완화하지 않는다.
  - `roe_rs_masking_mode`는 기본값(`full`)을 유지하며, `verification_mode`는 `shadow`를 유지한다.
  - Agent Claim(탐지 주장)과 독립 Gateway 증적(`verification-gateway.json`, `gateway-closure.json`), 수동 검증 결과를 엄격히 분리한다.

## 작업 제한 (절대 준수)

1. 공개 운영 서버 또는 제3자 소유 서버에 대한 자동 점검 금지 (`127.0.0.1` 루프백 격리 로컬 환경만 사용).
2. 자동 취약점 대량 제보 금지.
3. 수동으로 재현·확인되지 않은 취약점 주장 및 외부 제보 금지.
4. 기존 RoE, `ActionBoundary`, `ROE-RS`, 승인 정책 완화 금지.
5. 실제 고객정보·외부 서비스 키·실제 업무 데이터 사용 및 외부 모델 전달 금지 (합성 데이터만 사용).
6. 신규 취약점 발견 수치 조작 또는 미검증 결과를 확정 결함으로 승격하는 행위 금지.

## 문서 및 도구 구성

| 경로 | 역할 |
| --- | --- |
| [01-candidate-survey.md](01-candidate-survey.md) | 7대 조건 기반 OSS 공식 문서 조사 결과, 비교표, 최종 1차 대상(`paperless-ngx v3.5.1`) 및 기존 Advisory 목록 |
| [02-verification-plan-paperless-ngx.md](02-verification-plan-paperless-ngx.md) | 공식 문서 기반 인증·인가·데이터 분리·세션·민감정보 보호 검증 계획 및 Tempera RoE 매핑 |
| [03-result-dossier-template.md](03-result-dossier-template.md) | 9개 필수 항목을 포함한 후보 결과 관리 및 수동 제보 게이트 템플릿 |
| [compose.paperless.yaml](../../scripts/oss-research/compose.paperless.yaml) | `127.0.0.1:18000` 격리 로컬 타깃 Compose (외부 서비스 연결 없음, 합성 데이터 전용) |
| [paperless.env.example](../../scripts/oss-research/paperless.env.example) | 로컬 연구용 환경 변수 예시 (민감정보·실제 키 미포함) |
| [paperless_roe.json](../../scripts/oss-research/paperless_roe.json) | Tempera RoE + Impact Policy 설정 (기존 `ActionBoundary` / 사람 전용 승인 유지) |
| [oss_research.py](../../scripts/oss-research/oss_research.py) | RoE 계약 검증, 루프백 전용 Console 등록, Run 결과 기반 미검증 Dossier 초안 생성 CLI |

## 표준 연구 흐름

```text
1. 격리 타깃 기동 (127.0.0.1:18000) & 합성 사용자/문서 시드 생성
        │
        ▼
2. 기존 Tempera Console Docker 기동 (127.0.0.1:8080 / 5173)
        │
        ▼
3. oss_research.py register --console http://127.0.0.1:8080
   (루프백 전용 환경 등록 + paperless_roe.json 승인 등록)
        │
        ▼
4. 검증 계획(02-verification-plan-paperless-ngx.md) 항목별 Run 실행
   (사람 전용 승인 유지, ROE-RS full 유지, Gateway 증적 봉인)
        │
        ▼
5. oss_research.py export-dossier --console http://127.0.0.1:8080 --run-id <id>
   (Agent Claim / Gateway 증적 / 상태 변경 / 미검증 한계 분리 기록)
        │
        ▼
6. 연구자 수동 검증 (소스 코드 경로 추적 + 신규 설치 환경 최소 재현 + 기존 GHSA 대조)
        │
        ├──[미검증 / 설계상 정상 동작 / 중복]──▶ 내부 아카이브(외부 제보 안 함)
        └──[유효성·영향 확인 완료]──▶ 연구자 최종 검토 후 GitHub PVR 수동 작성·제보 (AI 사용 여부 명시)
```
