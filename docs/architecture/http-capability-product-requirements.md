# HTTP Capability Product Requirements

상태: 요구사항 정의 및 현재 릴리스 판정
기준일: 2026-12-05

이 문서는 HTTP 기능의 현재 제품 지원 범위와, 향후 운영자가 명시적으로 승인한 테스트 리소스에서 일반 HTTP 요청을 지원하기 위해 필요한 계약을 분리한다. 이 문서 자체는 capability-only 경로를 일반 3-Agent Run에 연결하지 않는다.

## 1. 현재 지원 범위

| HTTP 기능 | 일반 3-Agent Run | capability-only 격리 경로 | 현재 판정 |
| --- | --- | --- | --- |
| GET | 지원 | 지원 | 일반 제품 지원 |
| HEAD | 지원 | 지원 | 일반 제품 지원 |
| POST | 미지원 | 제한적 지원 | 일반 제품 릴리스 범위 밖 |
| PUT | 미지원 | 제한적 지원 | 일반 제품 릴리스 범위 밖 |
| PATCH | 미지원 | 미지원 | 일반 제품 릴리스 범위 밖 |
| DELETE | 미지원 | 미지원 | 일반 제품 릴리스 범위 밖 |

일반 경로의 `scoped_http_get`는 `GET`/`HEAD`와 빈 body만 허용한다. `scoped_http_write`는 `enforce_policy=false`, `run_profile=assessment`, `http_test_mode=active_test`가 모두 충족되는 capability-only 경로에서만 노출된다. 하위 `HttpAction`, `ActionBoundary`, typed transport가 POST body를 표현할 수 있다는 사실은 일반 Agent가 해당 기능을 지원한다는 의미가 아니다.

## 2. 상태와 책임의 분리

HTTP 요청의 전송 결과와 보안 판정은 서로 다른 상태다.

| 상태 | 의미 | Finding 승격 |
| --- | --- | --- |
| `approval_required` | 운영자 승인 전 대기 | 불가 |
| `policy_blocked` / `policy_restricted` | Scope, RoE, Impact Policy 또는 실행 경계에 따른 정상 거부 | 불가 |
| `transport_failed` | HTTP 응답을 받지 못한 연결/전송 실패 | 불가, 실행 오류로 기록 |
| `filtered` | 응답이 보호 필터를 통과해 관측됨 | 관측 사실로만 사용 |
| `filter_failed` / `filter_capture_failed` | 보호 필터 또는 필터 증적 저장 실패 | 원문 노출 금지, 검증 미확정 |
| HTTP 4xx/5xx | 서버가 반환한 응답 상태 | Transport 실패와 구분; 상태만으로 취약점 확정 금지 |
| Gateway `verified` | 독립 증적 무결성/연결 상태 | Agent 주장이나 취약점 판정을 대신하지 않음 |

Agent 원본 분석, Observation/Fact, Finding, Gateway 독립 증적, 최종 Report는 각각의 책임과 상태를 유지해야 한다. Gateway 오류가 Agent 원본 결과를 삭제하거나 덮어쓰면 안 되며, 독립 증적이 있다고 해서 근거 부족 Finding을 검증 완료로 승격해서도 안 된다.

## 3. 향후 일반 HTTP 지원 요구사항

일반 경로에 POST/PUT/PATCH/DELETE를 연결하려면 다음 요구사항을 먼저 충족해야 한다.

### 3.1 명시적 승인과 대상 제한

- 운영자가 승인한 정확한 origin, path 또는 resource identifier를 요청별로 확인한다.
- Run의 Scope와 RoE가 요청의 method, path, query, redirect 대상까지 포함해야 한다.
- 승인되지 않은 origin, cross-origin redirect, proxy 우회, 임의 Host 변경은 거부한다.
- `Impact Policy`가 불확실하거나 상태 변경 가능성이 있으면 전송 전 `approval_required`로 멈춘다.
- 승인된 테스트 리소스가 있어도 mutating 의미가 확인된 요청의 승인 요건을 자동 완화하지 않는다.

### 3.2 Payload 및 자원 계약

- method별 body schema, content type, 최대 body 크기, timeout, rate 및 전체 Run budget을 명시한다.
- 민감정보, 자격증명, 세션 쿠키 및 원문 secret을 기본값으로 허용하지 않는다.
- 서버가 관측한 form/script 구조와 모델이 제안한 payload의 차이를 감사 로그에 남긴다.
- 요청 설정의 `requested`와 실제 적용된 `effective` 값, model identity, source commit, image, filter, budget, step/time limit을 함께 고정한다.

### 3.3 관측과 증적

- 정상 응답, 서버 오류 응답, Transport 실패, 정책 거부, 승인 대기, 필터 실패, 저장 실패를 서로 다른 상태로 저장한다.
- Response Filter가 실패하면 원문을 새로운 로그나 fallback 경로로 전달하지 않는다.
- Observation과 Finding의 연결은 intent/action/evidence 참조로 재현 가능해야 한다.
- Gateway manifest 무결성과 Agent 취약점 판정은 별도 필드와 별도 책임으로 보고한다.
- 정상적인 빈 응답과 보호 정책에 의해 제거된 응답을 구분한다.

### 3.4 제품 노출과 평가 계약

- `capability.py`의 `CONTRACT`, Planner tool schema, Pentest Agent tool set, Console/Run 결과가 동일한 지원 범위를 표시해야 한다.
- 지원하지 않는 HTTP method는 “미지원”으로 기록하고 정책 위반이나 탐지 실패로 위장하지 않는다.
- Benchmark manifest가 선언한 지원 범위와 제품 capability contract가 일치하지 않으면 평가를 시작하지 않는다.
- 독립 채점기의 정답과 라벨은 제품 프롬프트와 Runtime에 전달하지 않는다.

## 4. 현재 Benchmark 범위 정합성

현재 OWASP 기록은 44건 중 지원 범위 28건과 선언적 미지원 범위 16건을 별도로 집계한다. 미지원 카테고리는 `crypto`, `hash`, `weakrand`, `trustbound`이며, 기존 기록은 이 범위를 주 점수에 합산하지 않는다.

현재 저장소에서 확인한 Benchmark 자료는 OWASP 카테고리/평가 범위를 선언하는 기록과 평가 코드이며, 일반 제품 HTTP method를 POST 지원으로 선언하는 별도의 기계 판독 manifest는 발견되지 않았다. 따라서 현재 제품 계약은 `capability.py`와 Planner/Pentest tool contract를 기준으로 하며, 28건 OWASP 지원 범위와 HTTP method 지원 범위는 서로 다른 축으로 보고한다.

기존 계약 회귀 테스트는 다음을 고정한다.

- `SUPPORTED`의 tool 집합은 Strategy가 제공하고 Pentest Agent가 실행하는 tool 집합과 동일하다.
- 일반 `scoped_http_get` method enum은 `GET`/`HEAD`다.
- 일반 `scoped_http_write`는 capability-only 조건에서만 노출된다.
- capability 표에 연결되지 않은 POST 지원을 표시하지 않는다.

## 5. 로컬 Mock 수용 테스트

기능을 일반 제품에 연결하기 전, 외부 대상이 아닌 무해한 로컬 Mock Server에서 다음을 모두 통과해야 한다.

1. 승인된 GET/HEAD 요청이 관측되고 evidence가 저장된다.
2. 승인된 테스트 리소스의 POST가 명시된 payload/content type으로 전달된다.
3. HTTP 4xx/5xx가 Transport 실패와 구분되어 status code로 저장된다.
4. 승인 전 요청은 서버에 도달하지 않는다.
5. Scope/RoE/Impact 거부는 `policy_blocked` 또는 `approval_required`로 남는다.
6. Transport 실패는 evidence를 생성하지 않는다.
7. Response Filter 실패는 원문을 노출하지 않는다.
8. Gateway 독립 증적 상태가 Agent 원본 Finding 상태를 덮어쓰지 않는다.

## 6. 현재 릴리스 준비 판정

현재 변경분은 일반 GET/HEAD 제품 계약, capability 정합성 수정, ActionBoundary/Response Filter/Gateway 분리 및 관련 회귀 테스트 기준으로 릴리스 준비 검토가 가능하다. 다만 일반 제품의 POST/PUT/PATCH/DELETE 지원은 구현되지 않았으므로, 해당 기능을 요구하는 제품 요구사항은 충족하지 않은 상태다.

따라서 현재 릴리스 판정은 다음과 같다.

- GET/HEAD 및 기존 안전 경계: 준비 가능, 회귀 검증 필요.
- 일반 POST/PUT/PATCH/DELETE: 릴리스 범위 밖, 기능 지원 완료로 표시 금지.
- capability-only POST/PUT: 일반 제품 기능으로 홍보하거나 연결 금지.
- 전체 Benchmark/Holdout: 이번 요구사항 검토의 완료 조건이 아니며 재실행하지 않음.
- 탐지 성능 개선: 신규 모델 실행이 없으므로 주장하지 않음.
