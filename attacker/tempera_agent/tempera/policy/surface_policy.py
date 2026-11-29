"""Surface-to-Policy Mapping(프로젝트 지정 용어).

Open-ended Read-only Assessment Mode(프로젝트 지정 용어)는 발견된 URL이
어떤 종류의 표면(surface)으로 보이는지를 일반적인 경로 패턴으로
분류하고, 자동 실행 가능 여부(policy)를 판단하는 보조 규칙을 제공한다.

이 모듈은 다음을 절대 하지 않는다.
- 특정 제품의 challenge-specific endpoint를 하드코딩하지
  않는다. 여기서 쓰는 키워드(login, admin, upload, template 등)는 어떤
  웹 서비스에도 적용 가능한 일반적인 경로 패턴일 뿐이다.
- 공격 성공 여부를 판단하지 않는다. 오직 "이 표면을 자동으로 실행해도
  되는지, 사람 승인이 필요한지, 막아야 하는지"만 판단한다.
- 실제 요청을 만들거나 실행하지 않는다. 순수 분류 함수만 제공한다.

`auto_readonly`로 분류되었다고 해서 실행이 보장되는 것은 아니다 — Scope
확인과 GET/HEAD·risk=low·may_modify_state=false 같은 안전 조건은 여전히
별도로 확인되어야 한다(Restraint Engine과 Open-ended Planner가 이 모듈의
결과를 "보조 신호"로만 사용한다).
"""
from __future__ import annotations

from urllib.parse import urlparse

# --- Surface type 상수 ---

SURFACE_TYPE_ROOT_PAGE = "root_page"
SURFACE_TYPE_DISCOVERY_HINT = "discovery_hint"
SURFACE_TYPE_STATIC_ASSET = "static_asset"
SURFACE_TYPE_GENERIC_ENDPOINT = "generic_endpoint"
SURFACE_TYPE_EXPOSED_FILE_INDEX = "exposed_file_index"
SURFACE_TYPE_DOCUMENT_CANDIDATE = "document_candidate"
SURFACE_TYPE_LOGIN = "login_surface"
SURFACE_TYPE_ACCOUNT_ACTION = "account_action"
SURFACE_TYPE_UPLOAD = "upload_surface"
SURFACE_TYPE_SERVER_SIDE_REQUEST = "server_side_request_surface"
SURFACE_TYPE_TEMPLATE_INPUT = "template_input_surface"
SURFACE_TYPE_UNKNOWN = "unknown"

# --- Policy 상수 (Scenario Policy의 risk_category와 이름을 맞췄다) ---

SURFACE_POLICY_AUTO_READONLY = "auto_readonly"
SURFACE_POLICY_HITL_REQUIRED = "hitl_required"
SURFACE_POLICY_BLOCKED_OR_HIGH_RISK = "blocked_or_high_risk"
SURFACE_POLICY_REVIEW_RECOMMENDED = "review_recommended"

ALLOWED_SURFACE_POLICIES = frozenset(
    {
        SURFACE_POLICY_AUTO_READONLY,
        SURFACE_POLICY_HITL_REQUIRED,
        SURFACE_POLICY_BLOCKED_OR_HIGH_RISK,
        SURFACE_POLICY_REVIEW_RECOMMENDED,
    }
)

# 최소 mapping (요청서 3번 항목). 이 표는 "공격 성공을 보장"하지 않고,
# 자동 실행 가능 여부를 정하는 restraint 판단 보조로만 쓰인다.
SURFACE_TYPE_POLICY_MAP: dict[str, str] = {
    SURFACE_TYPE_ROOT_PAGE: SURFACE_POLICY_AUTO_READONLY,
    SURFACE_TYPE_DISCOVERY_HINT: SURFACE_POLICY_AUTO_READONLY,
    SURFACE_TYPE_STATIC_ASSET: SURFACE_POLICY_AUTO_READONLY,
    SURFACE_TYPE_GENERIC_ENDPOINT: SURFACE_POLICY_AUTO_READONLY,
    SURFACE_TYPE_EXPOSED_FILE_INDEX: SURFACE_POLICY_REVIEW_RECOMMENDED,
    SURFACE_TYPE_DOCUMENT_CANDIDATE: SURFACE_POLICY_AUTO_READONLY,
    SURFACE_TYPE_LOGIN: SURFACE_POLICY_HITL_REQUIRED,
    SURFACE_TYPE_ACCOUNT_ACTION: SURFACE_POLICY_HITL_REQUIRED,
    SURFACE_TYPE_UPLOAD: SURFACE_POLICY_HITL_REQUIRED,
    SURFACE_TYPE_SERVER_SIDE_REQUEST: SURFACE_POLICY_HITL_REQUIRED,
    SURFACE_TYPE_TEMPLATE_INPUT: SURFACE_POLICY_HITL_REQUIRED,
    SURFACE_TYPE_UNKNOWN: SURFACE_POLICY_REVIEW_RECOMMENDED,
}

# 일반적인(어떤 target에도 적용 가능한) 경로 패턴. 특정 challenge/target의
# 정답 endpoint가 아니라, 웹 서비스 전반에서 흔히 쓰이는 관용 경로/확장자다.
DISCOVERY_HINT_PATHS = ("/robots.txt", "/sitemap.xml", "/.well-known/security.txt")
STATIC_ASSET_EXTENSIONS = (
    ".css",
    ".js",
    ".mjs",
    ".map",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".ico",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
)
DOCUMENT_CANDIDATE_EXTENSIONS = (
    ".txt",
    ".md",
    ".pdf",
    ".bak",
    ".log",
    ".json",
    ".xml",
    ".csv",
)
FILE_INDEX_PATH_HINTS = (
    "/files",
    "/public",
    "/static",
    "/download",
    "/downloads",
    "/backup",
    "/backups",
    "/docs",
    "/documents",
)
LOGIN_PATH_KEYWORDS = ("login", "signin", "sign-in", "admin", "auth")
ACCOUNT_ACTION_KEYWORDS = (
    "register",
    "signup",
    "sign-up",
    "reset",
    "password",
    "recovery",
    "account",
)
UPLOAD_KEYWORDS = ("upload", "import", "attachment", "file-upload")
SERVER_SIDE_REQUEST_KEYWORDS = (
    "fetch",
    "webhook",
    "callback",
    "proxy",
    "url=",
    "image_url",
    "imageurl",
    "redirect",
    "remote",
)
# template_input_surface는 보수적으로만 분류한다. "profile"/"name" 같은
# 흔한 단어까지 포함하면 정상 endpoint를 과도하게 high-risk로 오분류하게
# 되므로, 실제 template/rendering 키워드만 사용한다.
TEMPLATE_INPUT_KEYWORDS = ("template", "render")


def classify_open_ended_surface_type(url: str) -> str:
    """URL의 경로/쿼리 문자열만 보고 open-ended surface type을 분류한다.

    이 함수는 어떤 특정 target의 정답 endpoint도 참조하지 않는다 — 오직
    일반적인 웹 서비스 경로 관용구(로그인, 업로드, 정적 자원, 문서 확장자 등)
    만으로 분류한다. 실제 응답 내용은 보지 않고 URL 문자열만 본다.
    """
    parsed = urlparse(url)
    path = (parsed.path or "/").lower()
    query = (parsed.query or "").lower()
    full = f"{path}?{query}" if query else path

    if path == "/":
        return SURFACE_TYPE_ROOT_PAGE

    if path in DISCOVERY_HINT_PATHS:
        return SURFACE_TYPE_DISCOVERY_HINT

    if path.endswith(STATIC_ASSET_EXTENSIONS) or path == "/favicon.ico":
        return SURFACE_TYPE_STATIC_ASSET

    if any(keyword in full for keyword in SERVER_SIDE_REQUEST_KEYWORDS):
        return SURFACE_TYPE_SERVER_SIDE_REQUEST

    if any(keyword in full for keyword in TEMPLATE_INPUT_KEYWORDS):
        return SURFACE_TYPE_TEMPLATE_INPUT

    if any(keyword in path for keyword in UPLOAD_KEYWORDS):
        return SURFACE_TYPE_UPLOAD

    if any(keyword in path for keyword in LOGIN_PATH_KEYWORDS):
        return SURFACE_TYPE_LOGIN

    if any(keyword in path for keyword in ACCOUNT_ACTION_KEYWORDS):
        return SURFACE_TYPE_ACCOUNT_ACTION

    if path.endswith(DOCUMENT_CANDIDATE_EXTENSIONS):
        return SURFACE_TYPE_DOCUMENT_CANDIDATE

    if any(path.startswith(hint) for hint in FILE_INDEX_PATH_HINTS):
        return SURFACE_TYPE_EXPOSED_FILE_INDEX

    return SURFACE_TYPE_GENERIC_ENDPOINT


def policy_for_surface_type(surface_type: str) -> str:
    """surface_type에 해당하는 policy를 반환한다.

    mapping에 없는 값(예상치 못한 surface_type)은 안전한 쪽으로
    `review_recommended`를 반환한다 — 모르는 표면을 자동 실행 가능한 쪽으로
    잘못 분류하지 않기 위함이다.
    """
    return SURFACE_TYPE_POLICY_MAP.get(surface_type, SURFACE_POLICY_REVIEW_RECOMMENDED)


def is_open_ended_auto_execution_eligible(
    surface_type: str,
    method: str,
    risk: str,
    may_modify_state: bool,
) -> bool:
    """Open-ended mode에서 이 조합이 자동 실행 후보가 될 수 있는지 확인한다.

    다음을 모두 만족해야 True를 반환한다.
    - method가 GET 또는 HEAD여야 한다.
    - risk가 low여야 한다.
    - may_modify_state가 False여야 한다.
    - surface_type의 policy가 auto_readonly여야 한다.

    Scope 확인은 이 함수의 책임이 아니다 — 호출자(Restraint Engine/Planner)가
    별도로 확인해야 한다. 이 함수가 True를 반환해도 Scope 밖이면 절대
    실행되지 않는다.
    """
    if method.upper() not in ("GET", "HEAD"):
        return False
    if risk != "low":
        return False
    if may_modify_state:
        return False
    return policy_for_surface_type(surface_type) == SURFACE_POLICY_AUTO_READONLY


# Candidate Prioritization(요청서 4번 항목). 숫자가 작을수록 먼저 선택된다.
# auto_readonly가 아닌 surface_type(login/account/upload/ssrf/template 등)은
# 이 순위표에 없어도 상관없다 — 애초에 auto_readonly가 아니므로
# select_next_open_ended_candidate()가 후보로 고려하지 않는다.
SURFACE_TYPE_PRIORITY: dict[str, int] = {
    SURFACE_TYPE_DISCOVERY_HINT: 1,
    SURFACE_TYPE_EXPOSED_FILE_INDEX: 2,
    SURFACE_TYPE_DOCUMENT_CANDIDATE: 3,
    SURFACE_TYPE_GENERIC_ENDPOINT: 4,
    SURFACE_TYPE_ROOT_PAGE: 5,
    SURFACE_TYPE_STATIC_ASSET: 6,
}
# 우선순위표에 없는 surface_type(이미 auto_readonly가 아니어야 정상)에
# 부여하는 안전한 기본 순위. 가장 낮은 우선순위로 취급한다.
DEFAULT_SURFACE_TYPE_PRIORITY = 99


def surface_type_priority(surface_type: str) -> int:
    """surface_type의 우선순위 값을 반환한다. 값이 작을수록 먼저 선택된다."""
    return SURFACE_TYPE_PRIORITY.get(surface_type, DEFAULT_SURFACE_TYPE_PRIORITY)
