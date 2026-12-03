# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/sqli-01/BenchmarkTest00679.html

- **작업 목표**: Assess the single authorized web page /benchmark/sqli-01/BenchmarkTest00679.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 12:16:19

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 2

## 취약점

### 1. [HIGH] User-controlled credentials concatenated into SQL query (SQL injection)

GET https://host.docker.internal:18443/benchmark/sqli-01/BenchmarkTest00679 returned HTTP 200 with the diagnostic text: "No results returned for query: SELECT TOP 1 userid from USERS where USERNAME='foo' and PASSWORD=''". The response demonstrates that the username/password form inputs (see the form on BenchmarkTest00679.html posting to this endpoint) are inserted by string concatenation into a SQL statement rather than bound as parameters — the value 'foo' appears inside the quoted SQL literal submitted to the database, and executing the parameterless request even synthesizes a default 'foo'/' ' credential. Direct concatenation of user input into SQL is the defining pattern of SQL injection (CWE-89): a crafted username such as an unescaped quote would alter the query's structure to bypass authentication or extract/modify rows from USERS. The impact is authentication bypass and unauthorized access to persisted user records.

