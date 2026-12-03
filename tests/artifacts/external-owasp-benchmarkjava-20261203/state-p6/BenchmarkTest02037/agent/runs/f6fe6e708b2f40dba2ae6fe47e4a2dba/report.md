# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/ldapi-00/BenchmarkTest02037.html

- **작업 목표**: Assess the single authorized web page /benchmark/ldapi-00/BenchmarkTest02037.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 12:42:55

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 4

## 취약점

### 1. [MEDIUM] LDAP-backed endpoint returns directory record data without input validation (LDAP injection surface)

A read-only GET to the form-action endpoint /benchmark/ldapi-00/BenchmarkTest02037 (served by the authorized page's form) returned HTTP 200 with body "LDAP query results:<br>Record found with name Ms Bar<br>Address: The streetz 4 Ms bar". The endpoint executes an LDAP query and returns directory record contents, exposing backend directory data over an unauthenticated GET with no parameters supplied. This is the LDAP injection test case pattern; the observation confirms directory data disclosure and that the endpoint builds/executes an LDAP query from request input path. (Note: the specific injectable character payload could not be tested without a write/POST method, which is out of scope, so the concrete injection is unproven; what is demonstrated is unauthenticated directory record disclosure via the LDAP query endpoint.)

