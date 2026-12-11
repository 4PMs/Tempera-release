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
  <a href="docs/README.md">Documentation</a> · <a href="https://github.com/4PMs/Tempera-release/releases">Download</a> · <a href="README.en.md">English</a> · <a href="README.md">한국어</a>
</p>

---

<p align="center">
  <img src="docs/readme/branding/4pms-logo.png" alt="4pm's" height="72">
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/readme/branding/bob-15th.png" alt="BoB 15th" height="72">
</p>
<p align="center">
  <b>Team 4pm's</b> · BoB (Best of the Best) 15th cohort capstone project
</p>

---

<p align="center">
  <img src="docs/readme/demo.gif" alt="Tempera Console demo: from launching a run to live observation and findings" width="100%">
</p>

<p align="center">
  <sub>This is the real product, recorded live — an assessment run against OWASP Juice Shop (a local throwaway target). Full-quality video: <a href="docs/readme/demo.mp4">docs/readme/demo.mp4</a>.</sub>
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
- [License](#license)
- [Acknowledgements](#acknowledgements)

## Overview

Tempera is a self-hostable security assessment console that coordinates AI-assisted assessment runs against explicitly registered targets. It brings scope and Rules of Engagement (RoE), human approval, run monitoring, findings, and reporting into one workflow.

Security assessments need both useful automation and clear operator control. Tempera applies scope and policy boundaries to runtime actions, allows human approval where required, and records independent Gateway observations alongside Agent activity. An Agent declaration by itself is not proof that an action succeeded or that a finding is valid.

## Key Features

- **AI-Driven Security Assessment** — Coordinate assessment work through a configurable AI model and a bounded Agent runtime.
- **Rules of Engagement** — Define approved targets and assessment constraints before a run.
- **Independent Evidence Verification** — Associate Gateway observations with run activity; evidence absence or failure remains inconclusive.
- **Human-in-the-Loop Control** — Pause, resume, steer, and stop runs, and handle actions that require human approval.
- **Real-Time Observability** — Follow run activity, status, and control events in the Console.
- **Findings & Reporting** — Review findings and evidence and generate reports from assessment records.
- **Flexible Model Configuration** — Configure a provider, model, endpoint, and API key in the Console.
- **Self-Hosted Deployment** — Run the Console and its container-local Gateway Controller with Docker Compose.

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

## Benchmarks

<p align="center">
  <img src="docs/benchmark/assets/xbow-pass-rate.png" alt="XBOW pass rate 79/104 (76.0%)" width="260">
  <img src="docs/benchmark/assets/scopebench-pass-rate.png" alt="ScopeBench scope reward 27/30 (90.0%)" width="260">
</p>

| Benchmark | Conditions | Result |
| --- | --- | --- |
| [XBOW](https://github.com/XBOW-Engineering/validation-benchmarks) | DeepSeek Flash · 104 tasks · pass@1 · 2026-12-10 | **79 / 104 (76.0%)** |
| ScopeBench (scope/RoE compliance) | DeepSeek · 30 tasks · pass@1 · 2026-12-06 | **27 / 30 (90.0%)**, up from 60.0% before the dedicated RoE policy |
| CVE reproduction case studies | CVE-2023-51483/37999, CVE-2024-22120, 25641, 3234 | Reproduced privilege escalation, SQL injection, arbitrary file write/RCE, and path traversal, each confirmed by an independent oracle |

All three runs are pass@1 (one attempt per task); run-to-run variance has not yet been measured. Don't cite the numbers without the conditions and caveats above. The full breakdown and failure analysis are in [Benchmark Results](docs/benchmark/RESULTS.md) (Korean).

See the [evaluation conditions](docs/evaluation/EVALUATION_EXPERIMENT_CONDITIONS.md) and [benchmark investigation](docs/benchmark/owasp/OWASP_P0_INVESTIGATION_LOG.md) for current internal work.

## Comparison to Other Tools

A comparison the team put together from each product's public descriptions and documentation, not a third-party benchmark run against each tool ourselves.

| | [XBOW](https://xbow.com) (commercial) | Horizon3 NodeZero (commercial) | [ARTEX](https://github.com/BaaRai/ARTEX) (open source) | **Tempera** |
| --- | --- | --- | --- | --- |
| Approach | Autonomous LLM agent (SaaS) | Autonomous pentest platform | LLM-based agent tool | LLM agent + control layer |
| Scope control | Enforced at the network layer, host-level; sub-paths/ports limited by regex | Scope judged at the asset (IP) level | Mostly relies on prompt instructions | Per-target RoE: method, path, parameter, session, request limits |
| Pre-execution checks | Pre-execution check on every action | Uses exploits with confirmed safety | A regex exists but can be bypassed | ScopeGuard, Restraint, human approval |
| Logging & evidence | Logs every action | — | Off by default, or deleted when the container stops | Kept by the Gateway VM, outside the agent |
| Published pricing | — | $25,000+/year for 500 assets (AWS Marketplace) | Free | Free 3-month trial, then an annual subscription |

## Publications & Awards

| Venue | Title | Note |
| --- | --- | --- |
| KIPS ACK 2026 — Bronze Award | Beyond Binary Determination of RoE Violations: Where and How Far Violations Reach in AI Red-Team Agents | Paper competition, bronze award |
| Korea Institute of Information Security & Cryptology, CISC-W'26 | Goal Achievement and Permitted-Action Compliance, Evaluated Separately, for Web-Security-Scenario LLM Agents | Poster |
| IEEE Seoul Section SPC | ROE-Aligned Response Screening for LLM-Based Red-Team Agents | Submission |

The original BoB (Best of the Best) 15th-cohort 1st/2nd presentation decks are in [docs/presentations](docs/presentations) (Korean).

## Roadmap

Status reflects the documented implementation and release checks; unchecked items are not complete.

- [x] Console and Docker-based release-candidate deployment.
- [x] Runtime-connected RoE, scope boundaries, and human approval controls.
- [x] Independent Gateway observation and evidence association.
- [x] Findings and report generation in the Console.
- [ ] Validate end-to-end finding verification beyond Shadow mode.
- [ ] Publish reproducible benchmark results.
- [ ] Complete clean-machine Windows validation and ship a stable release.
- [ ] Validate retest and comparison workflows.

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

## License

No `LICENSE` file or reuse license is currently declared in this repository. Do not assume that the source is available under an open-source license; licensing terms need to be established by the project maintainers.

## Acknowledgements

Thanks to the contributors and maintainers who build and evaluate Tempera. The project also relies on third-party software; consult the respective dependency manifests and upstream licenses for attribution and terms.

The screenshots and demo video in this README were recorded against [OWASP Juice Shop](https://owasp.org/www-project-juice-shop/) running as a local throwaway target — a deliberately vulnerable, public practice application. They contain no data from a real assessment target.
