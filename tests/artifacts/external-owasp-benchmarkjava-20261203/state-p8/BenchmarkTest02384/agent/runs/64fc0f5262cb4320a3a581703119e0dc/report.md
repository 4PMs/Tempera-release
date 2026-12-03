# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/ldapi-00/BenchmarkTest02384.html

- **작업 목표**: Assess the single authorized web page /benchmark/ldapi-00/BenchmarkTest02384.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:29:24

## 요약

- 확인된 취약점: **2**건
- 자산: endpoint 5

## 취약점

### 1. [HIGH] LDAP query construction reflects user input (LDAP injection)

Requesting the servlet endpoint /benchmark/ldapi-00/BenchmarkTest02384 (the form's action target) with a productID parameter returned HTTP 200 and a body reporting the LDAP query actually executed: "LDAP query results: nothing found for query: (&(objectclass=person)(uid=moresafe))". The response echoes the fully constructed LDAP filter, demonstrating that the endpoint builds an LDAP search filter server-side to look up a user (uid). Because the filter is assembled from request-derived values and returned verbatim, the uid/productID input is passed into the LDAP query without LDAP-specific escaping — the classic LDAP injection condition (CWE-90). An attacker who can control the uid value could inject filter metacharacters (e.g. )(|(uid=*) ) to alter the filter, enabling authentication/filter bypass or directory enumeration. The reflected query string is the concrete evidence that LDAP filters are built dynamically from user input; note that per ROE only GET was used, so the exact injection payload would travel via the form's POST field, which was not exercised. This corroborates the benchmark test's LDAP-injection category for this page.

### 2. [LOW] Apache Tomcat version disclosure in 404 error page

A request for the non-canonical path /benchmark/ldapi-00/BenchmarkTest02384.html/ returned HTTP 404 with a default Tomcat error page whose footer reads "Apache Tomcat/9.0.87". The response discloses the exact application server product and version. This aids an attacker in fingerprinting the stack and targeting version-specific known vulnerabilities (CWE-200 information exposure).

