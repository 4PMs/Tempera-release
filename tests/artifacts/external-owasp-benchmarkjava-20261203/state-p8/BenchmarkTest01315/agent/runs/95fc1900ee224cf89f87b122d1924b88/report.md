# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/sqli-02/BenchmarkTest01315.html

- **작업 목표**: Assess the single authorized web page /benchmark/sqli-02/BenchmarkTest01315.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:39:39

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 3

## 취약점

### 1. [HIGH] SQL injection via foo parameter reflected in executed query

Requesting GET /benchmark/sqli-02/BenchmarkTest01315?productID=1&foo=foo returned the response body "Update complete for query: INSERT INTO users (username, password) VALUES ('foo','This_should_always_happen')". The attacker-controlled foo value is concatenated directly into a SQL statement rather than bound as a parameter, and the fully assembled SQL query is echoed back in the response. This demonstrates SQL injection (unescaped input reaching a SQL query) and additionally leaks the internal query structure to the client. The reflected value appearing verbatim inside the SQL string literal is concrete evidence of the injection point rather than mere reachability.

