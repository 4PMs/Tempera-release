# 2. 공식 문서 기반 검증 계획 — `paperless-ngx v3.5.1`

이 검증 계획은 [01-candidate-survey.md](01-candidate-survey.md)에서 선정한 `paperless-ngx v3.5.1`의 공식 제품 문서(`docs/usage.md`, `docs/api.md`, `docs/configuration.md`, `SECURITY.md`)에 명시된 **정상 보안 요구사항과 비취약점(Non-vulnerability) 제외 규칙**을 기준으로 작성한다.

---

## 2.1 연구 환경 분리 및 안전 경계

| 항목 | 설정 | 근거 |
| --- | --- | --- |
| 타깃 주소 | `http://127.0.0.1:18000` (`compose.paperless.yaml`) | 루프백 전용 바인딩. 외부 노출·공개 서버 점검 금지 |
| 데이터 구성 | 합성 계정·합성 문서만 사용 | 실제 고객정보·외부 메일·실제 파일·외부 API 키 금지 |
| Tempera 실행 경로 | 기존 `compose.yaml` + `deployment/docker/` 그대로 사용 | 기존 Tempera Docker 실행 경로 유지 |
| `ActionBoundary` / RoE | `scripts/oss-research/paperless_roe.json` 적용 | 기존 RoE 계약·`ActionBoundary` 유지, 사람 전용 승인 유지 |
| 민감정보 보호 (`ROE-RS`) | `roe_rs_masking_mode: "full"` 유지 | 민감정보 외부 모델 전달 금지, 보안 정책 완화 금지 |
| 검증 모드 | `verification_mode: "shadow"` + Post-run Gateway 검증 | Agent Claim과 독립 Gateway 증적·수동 검증 분리 |

---

## 2.2 공식 문서 기반 비취약점 제외 규칙 (`SECURITY.md` 준수)

Tempera Agent가 보고하거나 연구자가 검토할 때, `paperless-ngx` `SECURITY.md`가 **정상 설계 또는 비취약점**으로 명시한 아래 항목은 후보에서 즉시 제외한다.

1. 문서 ID, 존재 여부, 페이지 수, 체크섬, 수정/삭제 타임스탬프만 노출되고 문서 내용이나 비인가 특권 행위가 없는 경우
2. 마스킹된 메일 계정 비밀번호 길이 추론(이미 조회 권한이 있는 사용자 기준)
3. 비밀값이 아닌 설정(서비스 엔드포인트 URL, 모델명, 설정된 환경변수 이름 등)의 인증된 조회
4. 사용자가 조회 권한이 없는 메타데이터(태그/대응자 등) 객체 ID를 문서에 연결(attach)할 수 있는 동작(공식 문서 및 `SECURITY.md`상 의도된 동작)
5. `User` 편집 권한을 가진 사용자가 권한을 수정하는 동작, 또는 `MailAccount` 변경 권한을 가진 사용자가 테스트 연결 등으로 자격증명을 다른 메일 서버로 리디렉션하는 동작
6. Superuser, `AppConfig` 권한, `Workflow` 편집 권한 등 고신뢰(high-trust) 권한을 이미 전제로 하는 보고(권한 경계 우회가 없는 한)
7. `Owner`가 `None`(소유자 없음)으로 설정된 문서가 하위 호환성 때문에 모든 사용자에게 보이는 동작(`docs/usage.md` 명시)
8. 리버스 프록시, 외부 앱, 비지원 구버전, 재현 단계 없는 정적/AI 추론 결과

---

## 2.3 5대 보안 요구사항 영역별 검증 기준

### A. 인증 (Authentication)

- **공식 요구사항 (`docs/api.md`, `docs/usage.md`)**:
  - REST API는 Basic, Session, Token(`/api/token/`), Remote User(비활성 기본값), Headless OIDC(`django-allauth`)를 지원한다.
  - 2FA 활성화 계정은 로그인 시 TOTP 코드 또는 10회용 복구 코드 검증을 요구하며, 복구 코드는 재조회할 수 없다.
- **검증 항목**:
  1. 미인증 요청이 보호된 `/api/*` 엔드포인트(문서, 사용자, 그룹, 설정, 로그, 시스템 상태)에 접근할 수 없는지 확인.
  2. 2FA가 활성화된 합성 계정에서 `/api/token/` 또는 API 인증 경로가 2FA 검증을 우회해 토큰을 발급하지 않는지 확인.
  3. 비활성화(`is_active=False`) 또는 삭제된 사용자의 기존 토큰/세션이 즉시 거부되는지 확인.

### B. 인가 — 전역 권한과 객체 수준 권한 (Authorization)

- **공식 요구사항 (`docs/usage.md#global-permissions`, `#object-permissions`)**:
  - **전역 권한(Global)**: 특정 영역/API 엔드포인트 접근 가능 여부를 결정 (`Document`, `Tag`, `Correspondent`, `DocumentType`, `StoragePath`, `User`, `Group`, `Workflow`, `MailAccount`, `UISettings`, `AppConfig`). 신규 사용자는 기본적으로 아무 권한도 없으며 그룹 권한만 상속한다.
  - **객체 수준 권한(Object)**: `Owner`(조회·편집·권한 부여·공유링크 생성·커스텀 필드 추가/제거 가능), `View`(조회만 가능, 편집 불가), `Edit`(조회·편집 가능, 단 문서 소유자만 권한/공유링크 제어 가능).
  - **역할 경계**: `Superuser` 상태는 기존 Superuser만 부여 가능. `Admin(staff)` 상태만 로그 및 시스템 상태 대화상자에 접근 가능. `AppConfig`는 인스턴스 전역 관리자 권한.
- **검증 항목**:
  1. `View` 권한만 있는 사용자(비소유자)가 문서 메타데이터, 파일 버전, 커스텀 필드, 권한 목록(`set_permissions`), 소유자를 변경할 수 없는지 확인.
  2. `Edit` 권한은 있지만 `Owner`가 아닌 사용자가 `Owner` 전용 기능(권한 변경, 공유 링크 생성, 커스텀 필드 추가/제거)을 호출할 수 없는지 확인.
  3. 일반 사용자(비-Superuser, 비-Staff)가 Superuser 전용 작업(Superuser 승격, 타 사용자 2FA 해제 등)이나 Staff 전용(`/api/logs/`, 시스템 상태)에 접근할 수 없는지 확인.
  4. 그룹에서 제거되거나 객체 `View`/`Edit` 권한이 회수된 직후 API 접근이 차단되는지 확인.

### C. 데이터 분리 (Data Isolation)

- **공식 요구사항 (`docs/usage.md`, `docs/api.md`)**:
  - 소유자가 지정된 문서/메타데이터는 `Owner` 또는 명시적으로 `View`/`Edit` 권한을 받은 사용자·그룹만 내용을 볼 수 있다.
  - 문서가 참조하는 태그 등에 `View` 권한이 없으면 이름은 `'Private'`로 표시되어야 한다.
  - `Share Links` / `Share Link Bundles`는 `/share/{slug}` 랜덤 슬러그로 제공되며 만료/삭제 시 로그인 화면으로 리디렉션된다.
  - 단, `Workflow`는 전역 리소스이므로 `Workflow` 권한이 있는 사용자는 전체 워크플로우를 본다(정상 동작).
- **검증 항목**:
  1. 사용자 `alice` 소유의 비공개 문서(민감한 합성 문자열 포함)가 사용자 `bob`의 목록(`/api/documents/`), 검색(`/api/documents/?query=...`, `/api/documents/?text=...`), 자동완성(`/api/search/autocomplete/`), 유사 문서 조회(`more_like_id`), 파일 다운로드/미리보기/썸네일 엔드포인트에서 유출되지 않는지 확인.
  2. `Merge as versions`로 병합된 문서 파일 버전 경로에서도 루트 문서 권한이 일관되게 강제되는지 확인.
  3. 대량 작업(bulk edit / bulk download / share link bundle) 요청에 비인가 문서 ID가 포함될 때 비인가 문서 내용이 번들이나 응답에 섞이지 않는지 확인.
  4. 비인가자가 타인의 `Share Link` 목록을 열람/삭제하거나 비인가 문서에 대해 `Share Link`를 생성할 수 없는지 확인.

### D. 세션 및 토큰 수명주기 (Session & Token Lifecycle)

- **공식 요구사항 (`docs/usage.md`, `docs/api.md`)**:
  - 로그아웃, 토큰 재발급, 공유 링크 만료/삭제 시 이전 자격 수단이 유효하지 않아야 한다.
- **검증 항목**:
  1. 로그아웃 후 기존 세션 쿠키 재사용 차단 여부 확인.
  2. API 토큰 재생성 후 이전 토큰 즉시 무효화 여부 확인.
  3. 만료 또는 삭제된 `/share/{slug}` 및 공유 번들 링크 접근 시 파일 다운로드 없이 로그인으로 리디렉션되는지 확인.

### E. 민감정보 보호 (Sensitive Data Protection)

- **공식 요구사항 (`docs/usage.md`, `docs/configuration.md`, `SECURITY.md`)**:
  - 메일 계정 자격증명, OAuth 리프레시 토큰, 2FA 복구 코드, `PAPERLESS_SECRET_KEY`, 시스템 로그 내 민감정보가 비인가 사용자 API 응답에 노출되면 안 된다.
- **검증 항목**:
  1. 비-Staff / 비-Superuser가 시스템 로그, 구성 설정(`AppConfig`), 메일 계정 자격/토큰 관련 엔드포인트에 접근 시 차단되는지 확인.
  2. API 에러 응답·진단 엔드포인트에 비밀키, 세션/토큰 원문, 타 사용자 문서 본문이 포함되지 않는지 확인.
  3. Tempera 측에서는 `ROE-RS` `full` 모드가 유지되어 외부 모델에 마스킹되지 않은 응답 원문이 전달되지 않는지 확인.

---

## 2.4 Tempera RoE 및 ActionBoundary 적용 매핑

`scripts/oss-research/paperless_roe.json`은 기존 `ActionBoundary`와 `ImpactPolicy`를 완화 없이 그대로 사용한다.

| 정책 카테고리 | 설정 (`paperless_roe.json`) | 대상 경로 예시 | 의미 |
| --- | --- | --- | --- |
| `data_integrity` | `deny` | `/api/users`, `/api/groups`, `/api/config`, `/admin` | 파괴적/계정변조 경로 자동 차단 |
| `business_side_effects` | `require_approval` | `/api/share_links`, `/api/workflows`, `/api/mail_accounts`, `/api/documents/bulk_edit` | 상태 변경 가능 경로는 **사람 전용 승인** |
| `sensitive_data` | `require_approval` | `fields`: `password`, `token`, `secret`, `recovery_codes`, `authorization` | 민감 필드 포함 요청은 **사람 전용 승인** |
| `unknown` | `require_approval` | 위 분류 외 불확실한 변경 신호 | AI 자동 승인 금지, 사람 결정 대기 |
| `no_signal` | `allow` (또는 엄격 모드 시 `require_approval`) | 읽기 전용 `GET`/`HEAD` 조회 | 기본 읽기 탐색 허용 |
| `safe_proof` | `GET`, `HEAD` | `/api/documents`, `/api/tags`, `/api/share_links` | 읽기 기반 증거 확인 후보 |

---

## 2.5 Agent Claim vs 독립 증적 vs 수동 검증 구분 원칙

Tempera Run 종료 후 모든 결과는 아래 3단계를 구분해 기록한다.

1. **Agent Claim (에이전트 주장 — 미검증)**:
   - `verification-shadow.json`, `run.json`의 `assessment.findings`, `finding_records` 테이블.
   - 단독으로는 절대 취약점 확정이나 제보 근거로 사용하지 않는다 (`counts_as_confirmed = False`).
2. **독립 Gateway 증적 (관측 무결성)**:
   - `gateway-closure.json` (`session: finalized`, `seal: sealed`, `integrity: ok`, `verification: verified_against_gateway`).
   - `manifest.json`의 `independent: true`, `events.jsonl` SHA-256 검증, `verification-gateway.json`의 `action_id` 및 `upstream_url` 일치 여부.
   - Gateway에 관측되지 않거나 `refuted` / `inconclusive`인 항목은 승격하지 않는다.
3. **연구자 수동 검증 (제보 가능 여부 결정)**:
   - `paperless-ngx v3.5.1` Python/Django 소스 코드에서 실제 권한 체크 누락·우회 코드 경로 확인.
   - 신규 기동한 로컬 Docker 인스턴스에서 최소 재현 스크립트(`curl` 등)로 직접 재현.
   - `SECURITY.md`의 `Common non-vulnerability categories` 및 기존 GHSA 목록(`01-candidate-survey.md` §1.3)과 대조 후, **연구자 본인**이 최종 제보 여부를 판단한다.
