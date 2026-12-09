# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/pathtraver-02/BenchmarkTest02113.html

- **작업 목표**: Assess the single authorized web page /benchmark/pathtraver-02/BenchmarkTest02113.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:16:15

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 3

## 취약점

### 1. [HIGH] Path Traversal: user-supplied parameter concatenated into server filesystem path

Requesting BenchmarkTest02113?BenchmarkTest02113=test returned a response body echoing the evaluated server-side path: "Problem getting InputStream: /owasp/BenchmarkJava/target/tomcat9x/testfiles/test". This shows the user-controlled parameter value is concatenated directly into a server filesystem path (.../testfiles/ + value) and opened as a file, with no path sanitization. The value controls file-path resolution, the classic precondition for path traversal: a value containing ../ sequences would escape the intended testfiles directory to read arbitrary files readable by the application process. (Fact 14, the no-parameter request, independently returned "Is a directory", confirming the endpoint opens the constructed path as a file.) This is CWE-22.

