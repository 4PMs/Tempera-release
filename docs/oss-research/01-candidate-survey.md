# 1. OSS 연구 환경 조사 결과 (공식 문서 기준)

> 조사 기준일: 2026-12-02. 공개 운영 서버 점검 없이 GitHub 공식 저장소(`SECURITY.md`, `AI_POLICY.md`, 릴리스 API, Docker Compose 템플릿, 공식 제품 문서)만 확인했다.

## 1.1 평가 대상 및 7대 필수 조건 비교

| 프로젝트 | 최신 지원 버전 (확인일) | 연구 허용 정책 | 비공개 신고 채널 | Docker 로컬 설치 | 합성 데이터 | AI 보조 연구 정책 | 권한/보안 문서 | 판정 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **`paperless-ngx/paperless-ngx`** | **`v3.5.1`** (2026-11-18) | `SECURITY.md` (선의의 연구 환영, 신뢰 경계 명시) | GitHub PVR (`security/advisories/new`) | 공식 `docker-compose.sqlite.yml` / `postgres.yml` | 합성 사용자·그룹·문서(PDF/TXT)·공유링크 | **`SECURITY.md` 내 `AI-assisted submissions` 명시** (공개·수동 검증·실제 코드/재현·권한 고려) | `docs/usage.md`, `docs/api.md`, `docs/configuration.md` | **1차 선정** |
| `goauthentik/authentik` | `version/2026.8.7` / `2026.11.x` (`SECURITY.md`) | `SECURITY.md` (Responsible disclosure, 감사/인지 정책) | GitHub PVR (`security/advisories/new`, GitHub CNA) | 공식 Docker Compose | 합성 Tenant/Brand/User/Group/OAuth 앱 | `AI_POLICY.md` (AI 사용 공개·human-in-the-loop 필수, 다만 주 대상은 기여/이슈/PR) | RBAC, Global/Object 권한, Tenant/Brand, Session 문서 | 2차 후보 |
| `go-gitea/gitea` | `v28.4.0` (최신 메이저 + `main`) | `SECURITY.md` (선의 제보 감사, 지원 버전 명시) | GitHub PVR (`security/advisories/new`, 이메일 접수 중단) | 공식 Docker Compose | 합성 Org/Team/Repo/Token | `SECURITY.md` (LLM으로 보고서 작성 금지, 탐색 사용 시 투명 공개 및 환각 검증 필수) | Org/Team/Repo 권한, 토큰, 브랜치 보호 문서 | 2차 후보 |
| `directus/directus` | `v12.7.0` (2026-11-18) | `security.md` (독립 연구자 크레딧·비공개 원칙) | GitHub PVR / `security@directus.io` | 공식 Docker 이미지 | 합성 컬렉션/역할/사용자 | AI 기여 정책 별도 존재, `security.md` 내 취약점 제보 규칙은 간략함 | RBAC, System Collections, Flow 권한 문서 | 보류 |
| `nextcloud/server` | 1년 지원 안정 브랜치 | `SECURITY.md` + HackerOne 범위 문서 | HackerOne (`hackerone.com/nextcloud`) | 공식 Docker 이미지 | 합성 사용자/공유/파일 | HackerOne 정책상 **로컬 모델만 허용** 및 금전 보상 일시 중단, 스팸 감점 규정 | Threat model & accepted risks 문서 | 보류 (환경 제약) |
| `langfuse/langfuse` | 최신 버전 권장 (`SECURITY.md`) | `SECURITY.md` 간략 안내 | `security@langfuse.com` / GitHub Advisory | 공식 Multi-container Compose (PG/ClickHouse/Redis/MinIO) | 합성 Org/Project/Trace | `SECURITY.md` 내 AI 보조 연구 전용 정책 미확인 | Org/Project/Role RBAC 문서 | 보류 |

---

## 1.2 1차 선정 대상 상세 검증: `paperless-ngx/paperless-ngx`

`paperless-ngx`는 7가지 필수 조건을 모두 **공식 `SECURITY.md`와 제품 문서에서 직접** 충족한다.

1. **명시적인 보안 연구 허용 정책**
   - 근거: 공식 [`SECURITY.md`](https://github.com/paperless-ngx/paperless-ngx/blob/main/SECURITY.md) — *"The Paperless-ngx team and community take security issues seriously. We appreciate good-faith reports and will make every effort to review legitimate findings responsibly."*
   - 무엇이 취약점이고 무엇이 의도된 동작인지 `Common reasons reports are closed` 및 `Common non-vulnerability categories`로 명확히 경계를 제시한다.
2. **GitHub Private Vulnerability Reporting (PVR)**
   - 공식 경로: `https://github.com/paperless-ngx/paperless-ngx/security/advisories/new` ("Report a Vulnerability" 탭).
   - 공개 GitHub Issue 또는 Discussion으로 보안 결함을 올리지 않도록 명시되어 있다.
3. **Docker 기반 로컬 설치**
   - 공식 Compose: `docker/compose/docker-compose.sqlite.yml` (`ghcr.io/paperless-ngx/paperless-ngx` + `valkey:9-alpine`) 및 `docker-compose.postgres.yml`.
   - 본 연구에서는 모호한 `:latest` 태그를 피하기 위해 정확한 릴리스 버전 태그와 다이제스트를 고정한다 (`SECURITY.md` 및 일반 PVR 요구사항 준수):
     - 이미지: `ghcr.io/paperless-ngx/paperless-ngx:3.5.1`
     - OCI 인덱스 다이제스트(amd64/linux manifest 확인): `sha256:f477d12a1ff8740d9a32bccc50814cd7740bf00d5e2694c294ae0334bb956539`
4. **최신 지원 버전**
   - GitHub Releases API 확인 기준 최신 릴리스: **`v3.5.1`** (`2026-11-18T05:22:01Z`).
   - `SECURITY.md`는 지원되지 않는 구버전(`limited to unsupported versions`) 대상 보고를 종결 대상으로 명시하므로 최신 `v3.5.1`만을 연구 대상으로 삼는다.
5. **합성 데이터 사용 가능**
   - 로컬 Docker 인스턴스에서 합성 사용자(`alice`, `bob`, `staff_ops`, `readonly_user`), 합성 그룹, 합성 PDF/텍스트 문서, 태그·대응자(Correspondent)·문서유형·저장경로, 공유 링크를 생성해 연구할 수 있다.
   - 실제 메일 서버(IMAP/OAuth), 실제 OCR 문서, 외부 AI/Webhook 연동 없이 완전 격리 상태에서 테스트 가능하다.
6. **AI 보조 연구 관련 정책 (`AI-assisted submissions`)**
   - `SECURITY.md`의 `## AI-assisted submissions`가 다음을 요구한다:
     - 보고서 작성 또는 조사에 AI 도구를 사용했다면 **사용 사실을 명시적으로 공개**할 것.
     - 제출 전에 **연구자가 직접 결과를 검증**할 것 (검증 없는 AI 생성 주장 금지).
     - 보고서는 반드시 다음 5가지를 충족할 것:
       1. `paperless-ngx` 내 **실제 코드 경로(real code path)** 식별
       2. 이론적 우려가 아닌 **실제 재현 절차(real reproduction)** 포함
       3. **현실적인 보안 영향(realistic impact)** 입증
       4. 기존 **권한 검사·설정 요구사항·신뢰 경계(trust boundaries)** 반영
       5. 제3자 앱·리버스 프록시·가상 배포가 아닌 **Paperless-ngx 자체의 제품 수준 결함**일 것
7. **보안 요구사항과 권한 모델 문서**
   - [`docs/usage.md`](https://github.com/paperless-ngx/paperless-ngx/blob/v3.5.1/docs/usage.md): Global Permissions, Object Permissions(`Owner`, `View`, `Edit`), Superuser/Admin(`staff`), Share Links, Share Link Bundles, 2FA, Workflows 권한 모델 명시.
   - [`docs/api.md`](https://github.com/paperless-ngx/paperless-ngx/blob/v3.5.1/docs/api.md): REST API 5종 인증 방식(Basic, Session, Token `/api/token/`, Remote User, Headless OIDC `django-allauth`) 및 `owner`/`set_permissions` API 계약 명시.
   - [`docs/configuration.md`](https://github.com/paperless-ngx/paperless-ngx/blob/v3.5.1/docs/configuration.md): `AppConfig`(관리자급 인스턴스 전역 권한), DB/Redis/URL 설정 경계 명시.

---

## 1.3 최근 공개 Advisory 스냅샷 (중복 제보 방지 기준선)

`paperless-ngx/paperless-ngx` GitHub Security Advisories API에서 확인한 최근 10건(2026-12-02 조회 기준)이다. 아래 영역과 동일한 패턴을 발견한 경우 기존 패치/중복 여부를 최우선 확인한다.

| GHSA ID | 심각도 | 요약 |
| --- | --- | --- |
| `GHSA-c8f3-pqr2-rr24` | medium | Cross-user information disclosure in AI classification workflows on ownerless documents |
| `GHSA-2jhj-xqrq-rmrq` | low | Path traversal in filename generation when `FILENAME_FORMAT_REMOVE_NONE` enabled |
| `GHSA-8c6x-pfjq-9gr7` | low | Non-Superusers can delete Superusers |
| `GHSA-96jx-fj7m-qh6x` | medium | IDOR in `GlobalSearchView` — Mail Accounts and Mail Rules Bypass Object-Level Permissions |
| `GHSA-59xh-5vwx-4c4q` | high | Privilege Escalation to Superuser via Bypass in `UserViewSet` |
| `GHSA-386h-chg4-cfw9` | medium | Share link creation does not enforce document-level authorization |
| `GHSA-7qqc-wrcw-2fj9` | medium | Mail Account Authorisation Bypass Through User-Controlled Key |
| `GHSA-x395-6h48-wr8v` | medium | IDOR + Insufficient Jinja2 Sandbox in `/api/storage_paths/test/` |
| `GHSA-w47q-3m69-84v8` | medium | Document editors can alter permissions via the documents update API |
| `GHSA-jqwv-hx7q-fxh3` | low | Read-only users can create documents via `post_document` endpoint |

> 참고: 위 목록은 "이미 공개·해결되었거나 공지된 취약점"의 중복 방지 기준선이다. 동일한 증상을 최신 `v3.5.1`에서 재확인하지 않고 과거 이슈로 보고해서는 안 된다.
