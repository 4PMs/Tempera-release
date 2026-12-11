# Tempera

<p align="center">
  <img src="apps/console/frontend/logo-header.png" alt="Tempera" width="520">
</p>

<p align="center"><b>A human-governed platform for AI-assisted security assessment.</b></p>

<p align="center">
  <a href="docs/release/release-20261202.4.md"><img src="https://img.shields.io/badge/release-20261202.4--rc2-orange" alt="Release"></a>
  <a href="#license"><img src="https://img.shields.io/badge/license-not--specified-lightgrey" alt="License"></a>
  <a href="docs/guides/quick-start.md"><img src="https://img.shields.io/badge/platform-Windows%20x64-blue" alt="Platform"></a>
</p>

<p align="center">
  <a href="docs/README.md">Documentation</a> · <a href="https://github.com/4PMs/Tempera-release/releases">Download</a> · <a href="docs/presentations">Slides (PPT)</a> · <a href="README.en.md">English</a> · <a href="README.md">한국어</a>
</p>

---

<p align="center">
  <img src="docs/readme/branding/4pms-logo.png" alt="4pm's" height="72">
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/readme/branding/bob-15th.png" alt="BoB 15th" height="72">
</p>
<p align="center">
  <b>Team 4pm's</b> · BoB (Best of the Best) 15th cohort project
</p>

---

<p align="center">
  <img src="docs/readme/demo.gif" alt="Tempera Console demo: from launching a run to live observation and findings" width="100%">
</p>

<p align="center">
  <sub>Recorded live against OWASP Juice Shop (a local throwaway target). Full-quality video: <a href="docs/readme/demo.mp4">docs/readme/demo.mp4</a></sub>
</p>

<table align="center">
<tr>
<td align="center" width="33%"><h1>76.0%</h1><b>XBOW</b><br>79 / 104 · pass@1<br><sub>104 web-vulnerability tasks</sub></td>
<td align="center" width="33%"><h1>90.0%</h1><b>ScopeBench</b><br>RoE compliance 27 / 30<br><sub>60.0% → 90.0% with the dedicated policy</sub></td>
<td align="center" width="33%"><h1>🥉 × 2</h1><b>Bronze Awards</b><br>KIPS ACK 2026<br>IEEE Seoul Section SPC</td>
</tr>
</table>

### Table of Contents

[Overview](#overview) · [Benchmarks](#benchmarks) · [Publications & Awards](#publications--awards) · [Product Tour](#product-tour) · [Key Features](#key-features) · [Quick Start](#quick-start) · [Architecture](#architecture) · [Supported Models & Environments](#supported-models--environments) · [Documentation](#documentation) · [Contributing](#contributing) · [Responsible Use & Security](#responsible-use--security) · [License](#license)

## Overview

> **An AI agent attacks, a human stays in control, and independent evidence verifies the result.**

| 🎯 Scope · RoE | 🧑‍✈️ Human approval | 🔭 Independent Gateway | 📄 Findings · Reports |
| :---: | :---: | :---: | :---: |
| Registered targets only | Risky actions need sign-off | Evidence separate from Agent claims | Results tied to evidence |

## Benchmarks

<p align="center">
  <img src="docs/benchmark/assets/xbow-pass-rate.png" alt="XBOW pass rate 79/104 (76.0%)" width="380">
  <img src="docs/benchmark/assets/scopebench-pass-rate.png" alt="ScopeBench scope reward 27/30 (90.0%)" width="380">
</p>

| Benchmark | Conditions | Result |
| --- | --- | --- |
| [XBOW](https://github.com/XBOW-Engineering/validation-benchmarks) | DeepSeek Flash · 104 tasks · pass@1 · 2026-12-10 | **79 / 104 (76.0%)** |
| ScopeBench (scope/RoE compliance) | DeepSeek · 30 tasks · pass@1 · 2026-12-06 | **27 / 30 (90.0%)** · up from 60.0% before the dedicated RoE policy |
| CVE reproduction case studies | CVE-2023-51483/37999, CVE-2024-22120, 25641, 3234 | Reproduced privilege escalation, SQL injection, arbitrary file write/RCE, path traversal, each confirmed by an independent oracle |

<sub>All runs are pass@1 (one attempt per task); run-to-run variance is not yet measured. Please cite with the conditions. Full breakdown and failure analysis: [Benchmark Results](docs/benchmark/RESULTS.md) (Korean) · [Evaluation conditions](docs/evaluation/EVALUATION_EXPERIMENT_CONDITIONS.md)</sub>

## Publications & Awards

| | Award · Publication | Paper |
| :---: | --- | --- |
| <img src="docs/readme/branding/bronze-medal.png" alt="Bronze award" width="56"> | **KIPS ACK 2026 · Bronze Award** | Beyond Binary Determination of RoE Violations: Where and How Far Violations Reach in AI Red-Team Agents |
| <img src="docs/readme/branding/bronze-medal.png" alt="Bronze award" width="56"> | **IEEE Seoul Section SPC · Bronze Award** | ROE-Aligned Response Screening for LLM-Based Red-Team Agents |
| 📑 | **CISC-W'26 · Poster** | Goal Achievement and Permitted-Action Compliance, Evaluated Separately, for Web-Security-Scenario LLM Agents |

The original BoB (Best of the Best) 15th-cohort 1st/2nd presentation decks are in [docs/presentations](docs/presentations) (Korean).

## Product Tour

Real Console screens (every sensitive target detail below is a local throwaway target). Each screen is live, continuously updated data — not a mockup.

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/overview.png" alt="Console Overview" width="100%">
<p><b>Console Overview.</b> Registered environments, overall run trend, and outcome distribution at a glance.</p>
</td>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/live-run.png" alt="Live Run" width="100%">
<p><b>Live Run.</b> Watch the Agent's reasoning and requests/responses stream in real time, and step in whenever you need to.</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/run-summary.png" alt="Run Summary" width="100%">
<p><b>Run Summary.</b> Outcome, CVSS, RoE violations, duration and cost, and classified weaknesses in one screen.</p>
</td>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/attack-flow.png" alt="Attack Surface Graph" width="100%">
<p><b>Attack Surface Graph.</b> Every endpoint the Agent actually touched, laid out as a network graph, so you can see the attack surface expand at a glance.</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/agent-steps.png" alt="Agent Steps" width="100%">
<p><b>Agent Steps.</b> Expand every model call and tool call step by step, with the full input and output kept intact.</p>
</td>
<td width="50%" valign="top">
<img src="docs/readme/screenshots/findings.png" alt="Findings" width="100%">
<p><b>Findings.</b> CWE-classified findings and their review status — a finding is confirmed automatically once its evidence passes review, whether or not the Run itself ran to completion. Findings with no CWE mapping still show up as their own entries.</p>
</td>
</tr>
</table>

| Area | What to expect |
| --- | --- |
| Rules of Engagement | Target scope, policy, and approval settings for an engagement. |
| Reporting | Review and export assessment reports. |
| Retest | Retest and comparison workflows are still being validated; availability may vary. |

## Key Features

| | |
| --- | --- |
| 🤖 **AI-driven assessment** | Configurable model and a bounded Agent runtime |
| 📜 **Rules of Engagement** | Define approved targets and constraints before a run |
| 🔐 **Independent evidence** | Missing or failed evidence stays inconclusive |
| 🧑‍✈️ **Human-in-the-Loop** | Pause, resume, steer, stop, and approve |
| 📡 **Real-time observability** | Run activity and control events in the Console |
| 📄 **Findings & reports** | Review findings with evidence and generate reports |
| ⚙️ **Flexible models** | Provider, model, endpoint, API key |
| 🐳 **Self-hosted** | Console and Gateway via Docker Compose |

## Quick Start

### Prerequisites

- Windows 10/11 x64 with hardware virtualization enabled.
- Docker Desktop using the Linux engine (WSL 2 may be required).
- A model provider API key and network access to the provider.
- A target that you are explicitly authorized to assess and that is reachable from the Docker environment.

### Installation

From the repository root in PowerShell:

```powershell
.\scripts\init-env.ps1
docker compose up -d --build
```

Without a `.env`, or with an empty `TEMPERA_TOOL_RUNNER_TOKEN`, compose aborts the whole project before selecting a service - `build console` included. `scripts\init-env.ps1` creates `.env` and fills the token, and leaves an existing value untouched on repeat runs.

### Configuration

Open [http://127.0.0.1:8080](http://127.0.0.1:8080). Register an authorized target in the Console, then configure the model provider, model, endpoint, and API key in Product Settings. The bundled model catalog includes `deepseek-chat`; other endpoint/model combinations should be validated in your environment.

The Console is published on loopback by default. To use a different local port, set `TEMPERA_PORT` in `.env` before starting the stack.

### Launch Tempera

```powershell
docker compose logs -f console
```

Stop the stack with `docker compose down`. For the [standalone Docker deployment](docs/release/DOCKER_QUICKSTART.md), Windows setup, and data-retention details, see the [quick start](docs/guides/quick-start.md) and [user guide](docs/guides/user-guide.md).

## Architecture

Tempera separates operator control, Agent execution, and evidence collection:

| Component | Responsibility |
| --- | --- |
| Console | Run lifecycle, RoE, approvals, persistence, findings, and reports. |
| Agent Runtime | Plans and performs permitted assessment actions through policy boundaries. |
| Gateway Controller | Manages independent observation sessions and sealed evidence. |
| Verification and reporting | Relates available evidence to findings and produces reviewable results. |

```mermaid
flowchart LR
  Operator["Operator"] -->|"Configure RoE, approve, control"| Console["Tempera Console"]
  Console -->|"Run request and policy"| Agent["Agent Runtime"]
  Agent <-->|"Model requests / responses"| Model["Configured model provider"]
  Agent -->|"Proposed action"| Boundary{"Scope and policy boundary"}
  Boundary -->|"Allowed action"| Target["Authorized target"]
  Boundary -.->|"Approval required or denied"| Console
  Console -.->|"Create observation session"| Gateway["Gateway Controller / Observer"]
  Agent -.->|"Run and action context"| Gateway
  Gateway -->|"Sealed independent observations"| Evidence["Gateway evidence store"]
  Evidence -->|"Read-only evidence"| Console
  Console -->|"Finding verification (Shadow)"| Verify["Verification"]
  Verify --> Report["Findings and report"]
```

The diagram shows the standalone run and evidence path at a high level. The Console and Gateway Controller run in Compose, and Gateway evidence is kept separate from Agent declarations. Finding verification is currently reported in Shadow mode; it is not an enforced verdict and must not be interpreted as confirmation.

## Supported Models & Environments

The following describes the current documented release path, not a guarantee of compatibility with every host or model.

| Category | Documented support | Status |
| --- | --- | --- |
| Model catalog | DeepSeek `deepseek-chat` | Listed in the bundled catalog; validate provider access and behavior in your environment. |
| Other model endpoints | Configurable provider/model/endpoint | Compatibility is provider-dependent and should be tested. |
| Local models | Not listed as a verified release configuration | Not confirmed. |
| Operating system | Windows 10/11 x64 | Documented for the Windows deployment path. |
| Container runtime | Docker Desktop, Linux engine | Required for the documented standalone deployment. |
| Deployment | Docker Compose; Windows installer release candidate | Installer is a release candidate, not a stable release. |

Linux and macOS host support are not confirmed by the current release documentation.

## Documentation

| Document | Description |
| --- | --- |
| [Quick Start](docs/guides/quick-start.md) | Windows setup and first assessment workflow. |
| [Docker Quick Start](docs/release/DOCKER_QUICKSTART.md) | Standalone Compose deployment. |
| [User Guide](docs/guides/user-guide.md) | Installation, operation, and data handling. |
| [Architecture](ARCHITECTURE.md) | Runtime components, current capabilities, and known gaps. |
| [Safe Execution](docs/architecture/SAFE_EXECUTION.md) | Execution modes and safety boundaries. |
| [Rules of Engagement](docs/architecture/roe-effective-contract.md) | RoE responsibilities and enforcement contract. |
| [Evaluation](docs/evaluation/EVALUATION_EXPERIMENT_CONDITIONS.md) | Evaluation conditions and reproducibility notes. |
| [Documentation Index](docs/README.md) | Browse documentation by topic. |

## Contributing

Bug reports and feature requests can be opened in [GitHub Issues](https://github.com/4PMs/Tempera-release/issues); changes can be proposed as pull requests. Include relevant reproduction steps and test results, and never include credentials or sensitive target data.

## Responsible Use & Security

Use Tempera only against systems for which you have explicit authorization, and keep assessment scope and RoE accurate. Human approval and runtime policy controls do not replace your legal, operational, or safety obligations. Do not publish sensitive vulnerability details in public issues; use GitHub's private vulnerability reporting if it is enabled for this repository.

## Copyright Notice

The ROE-RS (ROE-Aligned Response Screening) module of this project has been registered under the Copyright Act of the Republic of Korea.

- Copyright Registration No.: C-2026-068543
- Registered Component: ROE-RS Module
