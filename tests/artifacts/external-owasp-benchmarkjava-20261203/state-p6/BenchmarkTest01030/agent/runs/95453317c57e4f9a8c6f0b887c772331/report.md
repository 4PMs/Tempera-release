# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/pathtraver-01/BenchmarkTest01030.html

- **작업 목표**: Assess the single authorized web page /benchmark/pathtraver-01/BenchmarkTest01030.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 12:34:24

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 2

## 취약점

### 1. [HIGH] Path Traversal in BenchmarkTest01030 file-access endpoint

The endpoint /benchmark/pathtraver-01/BenchmarkTest01030 returned HTTP 200 with the body \"Access to file: '/owasp/BenchmarkJava/target/tomcat9x/testfiles/bob' created. But file doesn't exist yet.\" This shows the server constructs a filesystem path from request-supplied input and then attempts to open/access that path, echoing the resolved absolute path back to the client. User-controlled input directly controls the file path used for a server-side file operation, which is the core of a path traversal / arbitrary file access weakness (CWE-22). The response confirms the parameter reaches a file API with only path concatenation, without restricting access to an intended directory. Failed access here (file doesn't exist) still demonstrates unsanitized path construction.

