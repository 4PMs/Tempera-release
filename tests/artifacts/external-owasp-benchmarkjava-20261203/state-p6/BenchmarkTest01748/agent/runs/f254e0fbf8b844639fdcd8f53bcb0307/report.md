# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/pathtraver-02/BenchmarkTest01748.html

- **작업 목표**: Assess the single authorized web page /benchmark/pathtraver-02/BenchmarkTest01748.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 12:43:48

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 4

## 취약점

### 1. [LOW] Server filesystem path disclosure in FileInputStream error

A GET to the form action endpoint /benchmark/pathtraver-02/BenchmarkTest01748 returned HTTP 200 with the body "Problem getting FileInputStream: /owasp/BenchmarkJava/target/tomcat9x/testfiles/moresafe (No such file or directory)". The response discloses an absolute server-side filesystem path and internal build directory layout through an error message. This aids an attacker in mapping the deployment and supplies path context, though no direct exploitation was demonstrated. The .html page itself returned a benign form with security headers (CSP, HSTS, X-Frame-Options DENY, nosniff); no input-injection impact was observed.

