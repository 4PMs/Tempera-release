# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/securecookie-00/BenchmarkTest01185.html

- **작업 목표**: Assess the single authorized web page /benchmark/securecookie-00/BenchmarkTest01185.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 12:29:05

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 5

## 취약점

### 1. [LOW] Verbose error page discloses Java stack trace and internal exception details

A GET to the handler endpoint returned HTTP 500 with a Tomcat exception report that discloses internal implementation detail: the exception message "An invalid character [32] was present in the Cookie value" and a Java stack trace including org.apache.tomcat.util.http.Rfc6265CookieProcessor.validateCookieValue and generateHeader. This reveals server/framework internals and stack frames to the client. The evidence demonstrates information exposure via verbose error output. Note: the stack trace frames visible in the filtered excerpt are limited, and this reflects an error-handling weakness (CWE-209), not a confirmed injection impact, which was not established.

