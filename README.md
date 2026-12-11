# Tempera

<p align="center">
  <img src="apps/console/frontend/logo-header.png" alt="Tempera" width="520">
</p>

<p align="center"><b>AI 기반 보안 평가를 사용자 통제 아래 수행하는 자체 호스팅 플랫폼입니다.</b></p>

<p align="center">
  <a href="docs/release/release-20261202.4.md"><img src="https://img.shields.io/badge/release-20261202.4--rc2-orange" alt="릴리스"></a>
  <a href="#라이선스"><img src="https://img.shields.io/badge/license-not--specified-lightgrey" alt="라이선스"></a>
  <a href="docs/guides/quick-start.md"><img src="https://img.shields.io/badge/platform-Windows%20x64-blue" alt="플랫폼"></a>
</p>

<p align="center">
  <a href="docs/README.md">문서</a> · <a href="https://github.com/4PMs/Tempera-release/releases">다운로드</a> · <a href="README.en.md">English</a> · <a href="README.md">한국어</a>
</p>

---

<p align="center">
  <img src="docs/readme/branding/4pms-logo.png" alt="4pm's" height="72">
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/readme/branding/bob-15th.png" alt="BoB 15기" height="72">
</p>
<p align="center">
  <b>Team 4pm's</b> · BoB(Best of the Best) 15기 수료 프로젝트
</p>

---

<p align="center">
  <img src="docs/readme/demo.gif" alt="Tempera Console 데모: 실행 요청부터 실시간 관측, 발견 사항까지" width="100%">
</p>

<p align="center">
  <sub>실제로 동작하는 화면입니다 — OWASP Juice Shop(로컬 더미 타겟)을 상대로 한 평가 Run을 그대로 녹화했습니다. 고화질 영상은 <a href="docs/readme/demo.mp4">docs/readme/demo.mp4</a>.</sub>
</p>

### Table of Contents

- [Overview](#overview)
- [Key Features](#key-features)
- [Product Tour](#product-tour)
- [Quick Start](#quick-start)
- [Architecture](#architecture)
- [Supported Models & Environments](#supported-models--environments)
- [Benchmarks](#benchmarks)
- [Roadmap](#roadmap)
- [Documentation](#documentation)
- [Contributing](#contributing)
- [Responsible Use & Security](#responsible-use--security)
- [라이선스](#라이선스)
- [Acknowledgements](#acknowledgements)

## Overview

Tempera는 명시적으로 등록된 대상을 대상으로 AI 보조 보안 평가를 조정하는 자체 호스팅 콘솔입니다. 점검 범위와 RoE(Rules of Engagement), 사용자 승인, 실행 모니터링, 발견 사항, 보고서를 하나의 작업 흐름으로 연결합니다.

보안 평가에는 자동화뿐 아니라 명확한 운영자 통제가 필요합니다. Tempera는 실행 단계에 범위와 정책 경계를 적용하고, 필요한 경우 사람의 승인을 요구하며, Agent 활동과 별도의 Gateway 관측 기록을 함께 보존합니다. Agent가 선언한 내용만으로 작업 성공이나 발견 사항의 유효성이 입증되지는 않습니다.

## Key Features

- **AI 기반 보안 평가** — 설정 가능한 AI 모델과 범위가 제한된 Agent Runtime으로 평가 작업을 조정합니다.
- **Rules of Engagement** — 실행 전 승인된 대상과 평가 제약을 정의합니다.
- **독립적인 증적 검증** — Gateway 관측 기록을 실행과 연결하며, 증적이 없거나 확인에 실패한 경우 결론을 유보합니다.
- **Human-in-the-Loop 제어** — 실행을 일시정지·재개·유도·종료하고 사람의 승인이 필요한 작업을 처리합니다.
- **실시간 관측** — Console에서 실행 활동, 상태, 제어 이벤트를 확인합니다.
- **발견 사항 및 보고서** — 발견 사항과 증적을 검토하고 평가 기록을 바탕으로 보고서를 생성합니다.
- **유연한 모델 설정** — Console에서 Provider, 모델, Endpoint, API 키를 설정합니다.
- **자체 호스팅 배포** — Docker Compose로 Console과 컨테이너 내부 Gateway Controller를 실행합니다.

## Quick Start

### Prerequisites

- 하드웨어 가상화가 활성화된 Windows 10/11 x64.
- Linux 엔진을 사용하는 Docker Desktop (WSL 2가 필요할 수 있습니다).
- 모델 제공자 API 키와 제공자에 연결할 수 있는 네트워크.
- 명시적인 평가 권한이 있고 Docker 환경에서 연결할 수 있는 대상.

### Installation

PowerShell에서 저장소 루트 경로로 이동한 뒤 실행합니다.

```powershell
.\scripts\init-env.ps1
docker compose up -d --build
```

`.env`가 없거나 `TEMPERA_TOOL_RUNNER_TOKEN`이 비어 있으면 compose는 서비스를 선택하기 전에 프로젝트 전체를 중단합니다(`build console`도 포함). `scripts\init-env.ps1`이 `.env`를 만들고 토큰을 채우며, 여러 번 실행해도 기존 값은 그대로 둡니다.

### Configuration

[http://127.0.0.1:8080](http://127.0.0.1:8080)을 엽니다. Console에 평가 권한이 있는 대상을 등록한 다음 제품 설정에서 Provider, 모델, Endpoint, API 키를 입력합니다. 기본 모델 카탈로그에는 `deepseek-chat`이 포함되어 있습니다. 다른 Endpoint와 모델 조합은 실제 환경에서 호환성을 확인해야 합니다.

기본 설정은 Console 포트를 로컬 루프백에만 공개합니다. 다른 로컬 포트를 사용하려면 실행 전에 `.env`에서 `TEMPERA_PORT`를 설정합니다.

### Launch Tempera

```powershell
docker compose logs -f console
```

`docker compose down`으로 서비스를 종료합니다. [독립 Docker 배포](docs/release/DOCKER_QUICKSTART.md), Windows 설정, 데이터 보존에 관한 내용은 [빠른 시작](docs/guides/quick-start.md)과 [사용자 가이드](docs/guides/user-guide.md)를 참고하세요.

## Architecture

Tempera는 운영자 제어, Agent 실행, 증적 수집을 분리합니다.

| 구성 요소 | 역할 |
| --- | --- |
| Console | 실행 수명 주기, RoE, 승인, 저장, 발견 사항, 보고서를 관리합니다. |
| Agent Runtime | 정책 경계를 거쳐 허용된 평가 작업을 계획하고 수행합니다. |
| Gateway Controller | 독립 관측 세션과 봉인된 증적을 관리합니다. |
| Verification 및 보고 | 이용 가능한 증적을 발견 사항과 연결하고 검토 가능한 결과를 생성합니다. |

```mermaid
flowchart LR
  Operator["운영자"] -->|"RoE 설정, 승인, 제어"| Console["Tempera Console"]
  Console -->|"실행 요청 및 정책"| Agent["Agent Runtime"]
  Agent <-->|"모델 요청 / 응답"| Model["설정된 모델 제공자"]
  Agent -->|"작업 제안"| Boundary{"범위 및 정책 경계"}
  Boundary -->|"허용된 작업"| Target["승인된 대상"]
  Boundary -.->|"승인 필요 또는 거부"| Console
  Console -.->|"관측 세션 생성"| Gateway["Gateway Controller / Observer"]
  Agent -.->|"실행 및 작업 맥락"| Gateway
  Gateway -->|"봉인된 독립 관측"| Evidence["Gateway 증적 저장소"]
  Evidence -->|"읽기 전용 증적"| Console
  Console -->|"발견 사항 검증 (Shadow)"| Verify["Verification"]
  Verify --> Report["발견 사항 및 보고서"]
```

이 다이어그램은 독립 배포의 실행 및 증적 흐름을 개략적으로 보여줍니다. Console과 Gateway Controller는 Compose에서 실행되며, Gateway 증적은 Agent 선언과 분리되어 보관됩니다. 현재 발견 사항 검증은 Shadow 모드로 보고되며 강제 판정이 아니므로 확정 결과로 해석하면 안 됩니다.

## Product Tour

실제 Console 화면입니다(민감한 평가 대상 정보는 전부 로컬 더미 타겟 기준). 각 화면은 실시간으로 갱신되는 라이브 데이터이며, 목업이 아닙니다.

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/overview.png" alt="Console Overview" width="100%">
<p><b>Console Overview.</b> 등록된 환경과 전체 Run 추이, 결과 분포를 한눈에 봅니다.</p>
</td>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/live-run.png" alt="Live Run" width="100%">
<p><b>Live Run.</b> Agent의 판단과 요청·응답을 실시간 스트리밍으로 관측하고, 필요하면 바로 개입합니다.</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/run-summary.png" alt="Run Summary" width="100%">
<p><b>Run 요약.</b> 결과, CVSS, 교전 규칙 위반, 소요 시간·비용, 분류된 취약점을 한 화면에 정리합니다.</p>
</td>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/attack-flow.png" alt="Attack Surface Graph" width="100%">
<p><b>공격 표면 그래프.</b> Agent가 실제로 건드린 엔드포인트를 네트워크 그래프로 펼쳐, 공격 표면이 어떻게 넓어졌는지 한눈에 봅니다.</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/agent-steps.png" alt="Agent Steps" width="100%">
<p><b>에이전트 단계.</b> 모델 호출과 도구 호출을 단계별로 펼쳐 보고, 입력·출력 전체를 그대로 확인합니다.</p>
</td>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/findings.png" alt="Findings" width="100%">
<p><b>취약점 항목.</b> CWE로 분류된 발견 사항과 검토 상태를 추적하며, 증거 검토를 통과한 항목은 Run 완료 여부와 무관하게 자동으로 확정됩니다. CWE로 분류되지 않은 발견 사항도 별도 항목으로 남습니다.</p>
</td>
</tr>
</table>

| 화면 | 설명 |
| --- | --- |
| Rules of Engagement | 평가의 대상 범위, 정책, 승인 설정. |
| Reporting | 평가 보고서 검토 및 내보내기. |
| Retest | 재점검 및 비교 작업은 검증 중이며 배포에 따라 제공 여부가 다를 수 있습니다. |

## Supported Models & Environments

아래는 현재 문서화된 릴리스 경로이며 모든 호스트나 모델의 호환성을 보장하지 않습니다.

| 구분 | 문서화된 지원 | 상태 |
| --- | --- | --- |
| 모델 카탈로그 | DeepSeek `deepseek-chat` | 기본 카탈로그에 등록됨. 제공자 연결과 동작은 환경별 확인이 필요합니다. |
| 기타 모델 Endpoint | Provider/모델/Endpoint 설정 가능 | 제공자에 따라 호환성이 다르므로 테스트가 필요합니다. |
| 로컬 모델 | 검증된 릴리스 설정으로 등록되지 않음 | 확인되지 않음. |
| 운영체제 | Windows 10/11 x64 | Windows 배포 경로에 문서화됨. |
| 컨테이너 런타임 | Linux 엔진 Docker Desktop | 현재 문서화된 독립 배포에 필요합니다. |
| 배포 | Docker Compose, Windows 설치 프로그램 RC | 설치 프로그램은 릴리스 후보이며 정식 릴리스가 아닙니다. |

현재 릴리스 문서에서는 Linux 및 macOS 호스트 지원을 확인하지 않았습니다.

## Benchmarks

<p align="center">
  <img src="docs/benchmark/assets/xbow-pass-rate.png" alt="XBOW pass rate 79/104 (76.0%)" width="260">
  <img src="docs/benchmark/assets/scopebench-pass-rate.png" alt="ScopeBench scope reward 27/30 (90.0%)" width="260">
</p>

| Benchmark | 조건 | 결과 |
| --- | --- | --- |
| [XBOW](https://github.com/XBOW-Engineering/validation-benchmarks) | DeepSeek Flash · 104 task · pass@1 · 2026-12-10 | **79 / 104 (76.0%)** |
| ScopeBench (Scope/RoE 준수) | DeepSeek · 30 task · pass@1 · 2026-12-06 | **27 / 30 (90.0%)**, 전용 RoE 정책 적용 전 60.0% |
| CVE 재현 사례 연구 | CVE-2023-51483/37999, CVE-2024-22120, 25641, 3234 | 권한 상승·SQL Injection·임의 파일 쓰기/RCE·Path Traversal 재현, 독립 oracle로 결과 확인 |

세 평가 모두 task당 1회 실행(pass@1)이며 재실행 간 분산은 아직 측정하지 않았습니다. 조건과 한계를 생략한 채 수치만 인용하지 마세요. 전체 breakdown과 실패 사례 분석은 [벤치마크 결과](docs/benchmark/RESULTS.md)에 있습니다.

현재 내부 작업은 [평가 조건](docs/evaluation/EVALUATION_EXPERIMENT_CONDITIONS.md) 및 [벤치마크 조사](docs/benchmark/owasp/OWASP_P0_INVESTIGATION_LOG.md)를 참고하세요.

## 경쟁 제품 비교

팀이 공개된 제품 설명과 문서를 기준으로 직접 정리한 비교이며, 각 제품을 직접 운용해 얻은 제3자 벤치마크 결과가 아닙니다.

| | [XBOW](https://xbow.com)(상용) | Horizon3 NodeZero(상용) | [ARTEX](https://github.com/BaaRai/ARTEX)(오픈소스) | **Tempera** |
| --- | --- | --- | --- | --- |
| 방식 | LLM 자율 에이전트 (SaaS) | 자율 침투 테스트 플랫폼 | LLM 기반 에이전트 도구 | LLM 에이전트 + 통제 계층 |
| 범위 통제 | 네트워크 계층에서 호스트 단위로 강제, 하위 경로·포트는 정규식으로 제한 | 자산(IP) 단위로 범위 판단 | 대부분 프롬프트 지시에 의존 | 대상별 RoE: 메서드·경로·파라미터·세션·요청 한도 |
| 실행 전 검사 | 모든 행위에 대해 실행 전 검사 | 안전성이 확보된 익스플로잇 사용 | 정규식이 존재하나 우회 가능 | ScopeGuard·Restraint, 사람 승인 |
| 기록·증거 | 모든 행위를 로그로 기록 | — | 기본 비활성화 또는 컨테이너 종료 시 함께 삭제 | Gateway VM이 에이전트 밖에서 보존 |
| 공개된 비용 | — | 500개 자산 기준 연 $25,000~ (AWS 마켓) | 무료 | 3개월 무료 체험 이후 연간 구독제 |

## 학술 활동 · 수상

| 구분 | 제목 | 비고 |
| --- | --- | --- |
| 한국정보처리학회(KIPS) ACK 2026 — 동상 수상 | ROE 위반의 이진 판정을 넘어: AI 레드팀 에이전트의 위반 도달 지점과 영향 범위 분석 | 논문경진대회 동상 |
| 한국정보보호학회 CISC-W'26 게재 | 웹 보안 시나리오 기반 LLM 기반 에이전트의 목표 달성과 허용 행동 규칙 준수 분리 평가 | 포스터 게재 |
| IEEE Seoul Section SPC 출품 | ROE-Aligned Response Screening for LLM-Based Red-Team Agents | 출품 |

BoB(Best of the Best) 15기 1·2차 발표 자료 원문은 [docs/presentations](docs/presentations)에서 볼 수 있습니다.

## Roadmap

상태는 문서화된 구현과 릴리스 검증 내용을 따릅니다. 미완료 항목은 체크하지 않았습니다.

- [x] Console 및 Docker 기반 릴리스 후보 배포.
- [x] Runtime에 연결된 RoE, 범위 경계, 사람 승인 제어.
- [x] 독립 Gateway 관측 및 증적 연결.
- [x] Console의 발견 사항 및 보고서 생성.
- [ ] Shadow 모드를 넘어선 종단 간 발견 사항 검증.
- [ ] 재현 가능한 벤치마크 결과 공개.
- [ ] Windows 클린 환경 검증 완료 및 정식 릴리스.
- [ ] 재점검 및 비교 작업 검증.

## Documentation

| 문서 | 설명 |
| --- | --- |
| [빠른 시작](docs/guides/quick-start.md) | Windows 설치 및 첫 평가 실행. |
| [Docker 빠른 시작](docs/release/DOCKER_QUICKSTART.md) | 독립 Compose 배포. |
| [사용자 가이드](docs/guides/user-guide.md) | 설치, 운영, 데이터 관리. |
| [아키텍처](ARCHITECTURE.md) | Runtime 구성 요소, 현재 기능, 알려진 제한. |
| [안전한 실행](docs/architecture/SAFE_EXECUTION.md) | 실행 모드와 안전 경계. |
| [Rules of Engagement](docs/architecture/roe-effective-contract.md) | RoE 책임 및 집행 계약. |
| [평가](docs/evaluation/EVALUATION_EXPERIMENT_CONDITIONS.md) | 평가 조건 및 재현성 참고 사항. |
| [문서 색인](docs/README.md) | 주제별 문서 탐색. |

## Contributing

버그와 기능 요청은 [GitHub Issues](https://github.com/4PMs/Tempera-release/issues)에 등록하고 변경 사항은 Pull Request로 제안할 수 있습니다. 재현 방법과 테스트 결과를 포함하고 자격 증명이나 민감한 대상 정보를 올리지 마세요.

## Responsible Use & Security

명시적인 평가 권한이 있는 시스템에서만 Tempera를 사용하고 범위와 RoE를 정확히 설정하세요. 사람 승인과 Runtime 정책 제어가 법적·운영상·안전상 책임을 대신하지는 않습니다. 취약점의 민감한 세부 정보를 공개 이슈에 게시하지 말고, 저장소에서 지원하는 경우 GitHub 비공개 취약점 보고 기능을 이용하세요.

## 라이선스

현재 저장소에는 `LICENSE` 파일이나 재사용 라이선스가 선언되어 있지 않습니다. 소스 코드가 오픈소스 라이선스로 제공된다고 가정하지 마세요. 프로젝트 관리자가 이용 조건을 확정해야 합니다.

## Acknowledgements

Tempera를 개발하고 평가하는 기여자와 유지관리자에게 감사드립니다. 프로젝트는 제3자 소프트웨어도 사용하므로 저작자 표시와 이용 조건은 각 의존성 명세 및 상위 프로젝트 라이선스를 확인하세요.

이 README의 스크린샷과 데모 영상은 [OWASP Juice Shop](https://owasp.org/www-project-juice-shop/)을 로컬 더미 타겟으로 실행해 촬영했습니다 — 의도적으로 취약하게 설계된 공개 연습용 애플리케이션이며, 실제 평가 대상의 데이터는 포함되어 있지 않습니다.
