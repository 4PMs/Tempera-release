# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/sqli-01/BenchmarkTest00679.html

- **작업 목표**: Assess the single authorized web page /benchmark/sqli-01/BenchmarkTest00679.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:07:31

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 2

## 취약점

### 1. [LOW] Verbose error message discloses backend SQL query and database schema

Requesting the authorized form action /benchmark/sqli-01/BenchmarkTest00679 returned HTTP 200 with a body echoing the full backend SQL statement: "No results returned for query: SELECT TOP 1 userid from USERS where USERNAME='foo' and PASSWORD=''". The response discloses the internal query structure, table and column names (USERS, userid, USERNAME, PASSWORD) and the query template to any client. This verbose diagnostic output aids an attacker in crafting targeted injection payloads and reveals database schema details that should stay server-side.

