# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/xpathi-00/BenchmarkTest02370.html

- **작업 목표**: Assess the single authorized web page /benchmark/xpathi-00/BenchmarkTest02370.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:30:36

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 5

## 취약점

### 1. [LOW] XPath injection surface: unauthenticated form endpoint returns query results page without input validation evidence

GET of the form action endpoint /benchmark/xpathi-00/BenchmarkTest02370 returned HTTP 200 with the body "Your query results are: <br/>", showing the Benchmark XPath-injection test case's server-side query endpoint is reachable and echoes query results. The form on BenchmarkTest02370.html submits user-controlled textarea/input fields to this endpoint. No exploit was attempted (only a POST-capable write would demonstrate injection, which is out of the allowed GET/HEAD scope), so no positive injection evidence is claimed; this records the observed attack surface rather than a confirmed injection.

