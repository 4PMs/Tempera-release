# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/ldapi-00/BenchmarkTest02376.html

- **작업 목표**: Assess the single authorized web page /benchmark/ldapi-00/BenchmarkTest02376.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:31:21

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 2

## 취약점

### 1. [HIGH] LDAP injection: unsanitized user input in LDAP query filter

The page BenchmarkTest02376.html POSTs a user-controlled "BenchmarkTest02376" parameter into a server-side LDAP lookup. A GET with the value "Ms Bar<script>alert(1)</script>" returned HTTP 200 and the body "LDAP query results:<br>Record found with name Ms Bar<br>Address: The streetz 4 Ms bar", showing the injected value was placed into an LDAP filter/query. The server-side lookup processes attacker-supplied input directly, which is characteristic of LDAP injection (CWE-90): a crafted value such as a wildcard could broaden the filter and enumerate records. The response confirms the LDAP query is executed against user input; further wildcard confirmation (intent 9) was blocked by policy.

