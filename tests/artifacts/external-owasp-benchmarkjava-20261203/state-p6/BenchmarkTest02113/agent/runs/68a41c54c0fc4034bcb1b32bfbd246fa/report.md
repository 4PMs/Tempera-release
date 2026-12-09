# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/pathtraver-02/BenchmarkTest02113.html

- **작업 목표**: Assess the single authorized web page /benchmark/pathtraver-02/BenchmarkTest02113.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 12:26:10

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 2

## 취약점

### 1. [HIGH] Path traversal in BenchmarkTest02113 parameter (path built from user input)

A GET to /benchmark/pathtraver-02/BenchmarkTest02113 with BenchmarkTest02113=..%2F..%2F..%2Fetc%2Fpasswd (traversal sequences URL-encoded) caused the application to construct a file path directly from the attacker-supplied parameter value and attempt to open it. The response body leaks the resulting internal path: "Problem getting InputStream: /owasp/BenchmarkJava/target/tomcat9x/testfiles/../../../etc/passwd", showing the traversal sequences were decoded and appended to a server-side base path rather than being normalized or rejected. This is an unsanitized path construction from user input that reaches a file-read sink, the defining behavior of a path traversal weakness (CWE-22). The request was non-destructive; no arbitrary file content was returned in this observation (the read failed), so the demonstrated impact is the attacker-controlled path reaching the file access routine and disclosing server filesystem layout.

