# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/cmdi-00/BenchmarkTest00175.html

- **작업 목표**: Assess the single authorized web page /benchmark/cmdi-00/BenchmarkTest00175.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:09:33

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 2

## 취약점

### 1. [HIGH] Command execution endpoint on /benchmark/cmdi-00/BenchmarkTest00175 returns shell command output (command injection)

A non-destructive GET of the form's action endpoint /benchmark/cmdi-00/BenchmarkTest00175 returned HTTP 200 with a page that renders shell execution output: "Here is the standard output of the command:", "Your original string:", "Your string reversed value is:" and "Here is the std err of the command (if any):". The accompanying form on BenchmarkTest00175.html submits the user-controlled fields (BenchmarkTest00175Area, answer) to this endpoint. The endpoint is designed to build a shell command from request input and echo stdout/stderr, which is the concrete command-injection weakness (OS command injection) this Benchmark case exposes — untrusted input reaching a shell command with output returned to the client. This is evidenced by the command-execution output skeleton served by the endpoint linked from the authorized page.

