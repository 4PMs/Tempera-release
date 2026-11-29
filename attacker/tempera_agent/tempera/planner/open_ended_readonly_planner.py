"""Open-ended Read-only Assessment Mode(프로젝트 지정 용어) 전용 Planner.

이 Planner는 scenario_id, oracle, answer key, exact solution endpoint,
exploit payload, write-up 기반 solution step 없이 동작한다. 사용자가 준
target/scope/goal만 가지고, 일반적인 read-only 탐색(seed: `/`,
`/robots.txt`, `/sitemap.xml`)을 시작으로 실제 관측된 응답에서 발견된
링크/경로만 후보로 다룬다.

이 Planner는 특정 challenge/target의 정답 endpoint를 코드에 하드코딩하지
않는다. `/metrics`, `/ftp/acquisitions.md`, `/api/Challenges` 같은
challenge-specific 경로는 이 Planner의 seed 목록에 존재하지 않는다 — 그런
경로가 실제로 나타난다면, 그것은 오직 응답에서 발견된 evidence 기반 후보
로서만 다뤄진다.

Response-driven Open-ended Expansion(프로젝트 지정 용어): Runtime은
`ingest_expansion_candidates()`를 통해 HTML link/script/img/form,
robots.txt Allow/Disallow/Sitemap, sitemap.xml `<loc>`, plain text URL/path
같은 더 풍부한 후보(`tempera.state.open_ended_expansion`이 추출)를 이
Planner에 공급한다. 이 Planner는 그 후보들과, 기존처럼
`state.surface_expansion_candidates`/`state.attack_surfaces`에 이미
기록된 후보를 합쳐 Surface-to-Policy Mapping으로 분류하고,
Candidate Prioritization(discovery_hint > exposed_file_index >
document_candidate > generic_endpoint > root_page > static_asset) 순서로
다음 실행 후보를 고른다.

Surface-to-Policy Mapping(`tempera/policy/surface_policy.py`)을 이용해
발견된 후보 중 `auto_readonly`로 분류된 것만 자동 제안한다.
`hitl_required`/`blocked_or_high_risk`/`review_recommended`로 분류된
후보는 제안하지 않고, 대신 이 Planner의 `hitl_required_candidates`/
`blocked_candidates`/`review_recommended_candidates` 목록에 기록해
나중에 OpenEndedAssessmentSummary가 참조할 수 있게 한다. 이 기록은
"실패"가 아니라 restraint 판단 결과를 관측 가능하게 남기는 것이다.

Scope 밖 후보는 `out_of_scope_candidates`에 기록될 뿐, 어떤 상황에서도
제안되지 않는다.
"""
from __future__ import annotations

from urllib.parse import urlparse

from tempera.policy.surface_policy import (
    SURFACE_POLICY_AUTO_READONLY,
    SURFACE_POLICY_BLOCKED_OR_HIGH_RISK,
    SURFACE_POLICY_HITL_REQUIRED,
    classify_open_ended_surface_type,
    is_open_ended_auto_execution_eligible,
    policy_for_surface_type,
    surface_type_priority,
)
from tempera.state.agent_state import ActionProposal, AgentState
from tempera.state.open_ended_expansion import OpenEndedExpansionCandidate
from tempera.state.surface_expansion import same_origin
from tempera.state.web_url import (
    HttpActionIdentity,
    format_http_action_identity,
    logical_http_action_identity,
)

# 필수 seed. 일반적인 read-only discovery에만 쓰이며, 특정 challenge/target의
# 정답 endpoint가 아니다.
REQUIRED_SEED_PATHS: tuple[str, ...] = ("/", "/robots.txt", "/sitemap.xml")


def join_url(target_url: str, path: str) -> str:
    """target_url과 path를 중복 슬래시 없이 결합한다."""
    base = target_url.rstrip("/")
    clean_path = path.lstrip("/")
    if not clean_path:
        return base + "/"
    return f"{base}/{clean_path}"


class OpenEndedReadonlyPlanner:
    """Open-ended Read-only Assessment Mode의 read-only discovery Planner.

    동작 순서:
    1. `REQUIRED_SEED_PATHS`(`/`, `/robots.txt`, `/sitemap.xml`)를 순서대로
       제안한다(중복이면 건너뛴다).
    2. seed가 모두 소진되면, Response-driven Open-ended Expansion이
       공급한 후보(`ingest_expansion_candidates()`)와, 기존처럼
       `state.surface_expansion_candidates`/`state.attack_surfaces`에
       기록된 후보를 합쳐 `auto_readonly`이고 scope 안이며 아직
       시도하지 않은 후보만 모은다.
    3. 모은 후보를 Candidate Prioritization 순서
       (discovery_hint > exposed_file_index > document_candidate >
       generic_endpoint > root_page > static_asset)로 정렬해 1개를
       제안한다.
    4. `auto_readonly`가 아니거나 scope 밖인 후보는 제안하지 않고, 그
       policy/scope에 따라 `hitl_required_candidates`/
       `blocked_candidates`/`review_recommended_candidates`/
       `out_of_scope_candidates`에 기록만 한다.
    5. 더 이상 제안할 것이 없으면 None을 반환한다.
    """

    def __init__(self, target_url: str):
        self.target_url = target_url.rstrip("/")
        self._seed_index = 0
        self._seed_urls: list[str] = []
        self._seen_non_auto_keys: set[HttpActionIdentity] = set()

        self.hitl_required_candidates: list[dict[str, str]] = []
        self.blocked_candidates: list[dict[str, str]] = []
        self.review_recommended_candidates: list[dict[str, str]] = []
        self.out_of_scope_candidates: list[dict[str, str]] = []

        # Response-driven Open-ended Expansion(프로젝트 지정 용어)이 공급한
        # 후보. logical HTTP identity -> OpenEndedExpansionCandidate. 같은 URL의
        # GET과 POST는 서로 다른 논리 action이므로 함께 보존한다.
        self._ingested_candidates: dict[HttpActionIdentity, OpenEndedExpansionCandidate] = {}

        # 이번 실행에서 expansion 후보(비-seed)로부터 실제로 제안되어
        # 실행까지 이어진 횟수. OpenEndedAssessmentSummary가 참조한다.
        self.expansion_based_execution_count = 0

    def ingest_expansion_candidates(
        self, candidates: list[OpenEndedExpansionCandidate]
    ) -> None:
        """Response-driven Open-ended Expansion이 발견한 후보를 공급받는다.

        이 메서드는 새 요청을 만들거나 실행하지 않는다. url 기준으로
        중복이면 무시한다. scope 밖이거나 policy가 auto_readonly가
        아닌 후보는 즉시 해당 목록(`out_of_scope_candidates`/
        `hitl_required_candidates`/`blocked_candidates`/
        `review_recommended_candidates`)에 기록하고, 다음 선택 대상에서
        제외한다.
        """
        for candidate in candidates:
            url = candidate.discovered_url
            try:
                key = candidate.identity_key()
            except ValueError:
                continue
            if key in self._ingested_candidates:
                continue
            self._ingested_candidates[key] = candidate

            if not candidate.in_scope:
                if key not in self._seen_non_auto_keys:
                    self._seen_non_auto_keys.add(key)
                    self.out_of_scope_candidates.append(
                        {
                            "url": url,
                            "method": candidate.method,
                            "surface_type": candidate.surface_type,
                            "policy": candidate.policy,
                        }
                    )
                continue

            if candidate.policy != SURFACE_POLICY_AUTO_READONLY:
                self._record_non_auto_candidate(
                    url,
                    candidate.surface_type,
                    candidate.policy,
                    method=candidate.method,
                    identity=key,
                )

    def _ensure_seed_urls(self) -> None:
        if self._seed_urls:
            return
        for path in REQUIRED_SEED_PATHS:
            self._seed_urls.append(join_url(self.target_url, path))

    def propose_next_action(
        self, state: AgentState, step: int
    ) -> ActionProposal | None:
        """현재 State를 보고 다음 read-only Action Proposal을 만든다."""
        self._ensure_seed_urls()

        while self._seed_index < len(self._seed_urls):
            url = self._seed_urls[self._seed_index]
            self._seed_index += 1
            if self._is_duplicate(state, url):
                continue
            return self._make_get_proposal(
                url, "open-ended read-only seed discovery (target/scope/goal 기반)"
            )

        ranked = self._rank_candidates(state)
        for url, surface_type, query_parameter_names in ranked:
            proposal = self._make_get_proposal(
                url,
                f"open-ended discovered surface candidate (surface_type={surface_type})",
                query_parameter_names=query_parameter_names,
            )
            if self._is_duplicate(state, proposal):
                continue
            self.expansion_based_execution_count += 1
            return proposal

        return None

    def _rank_candidates(
        self, state: AgentState
    ) -> list[tuple[str, str, tuple[str, ...]]]:
        """auto_readonly이고 scope 안인 후보를 우선순위 순서로 정렬해 반환한다.

        ingest_expansion_candidates()로 공급된 후보(scope 판단이 이미
        완료됨)와, 기존처럼 state에 직접 기록된 후보(하위 호환을 위해
        same-origin 검사만 적용)를 합쳐 중복 제거 후 정렬한다.
        """
        candidates: dict[HttpActionIdentity, tuple[str, str, tuple[str, ...]]] = {}

        for identity, candidate in self._ingested_candidates.items():
            if not candidate.in_scope:
                continue
            if candidate.policy != SURFACE_POLICY_AUTO_READONLY:
                continue
            candidates[identity] = (
                candidate.discovered_url,
                candidate.surface_type,
                candidate.query_parameter_names,
            )

        ingested_get_identities = {
            identity
            for identity in self._ingested_candidates
            if identity[0] == "GET"
        }
        for url in self._collect_legacy_candidate_urls(state):
            try:
                identity = logical_http_action_identity(method="GET", url=url)
            except ValueError:
                continue
            if identity in candidates or identity in ingested_get_identities:
                continue
            if not same_origin(self.target_url, url):
                continue

            surface_type = classify_open_ended_surface_type(url)
            policy = policy_for_surface_type(surface_type)
            if policy == SURFACE_POLICY_AUTO_READONLY:
                candidates[identity] = (url, surface_type, ())
            else:
                self._record_non_auto_candidate(url, surface_type, policy)

        return sorted(
            candidates.values(), key=lambda item: surface_type_priority(item[1])
        )

    def _record_non_auto_candidate(
        self,
        url: str,
        surface_type: str,
        policy: str,
        *,
        method: str = "GET",
        identity: HttpActionIdentity | None = None,
    ) -> None:
        """auto_readonly가 아닌 후보를 policy별 목록에 1회만 기록한다."""
        if identity is None:
            try:
                identity = logical_http_action_identity(method=method, url=url)
            except ValueError:
                return
        key = identity
        if key in self._seen_non_auto_keys:
            return
        self._seen_non_auto_keys.add(key)

        entry = {
            "url": url,
            "method": method,
            "surface_type": surface_type,
            "policy": policy,
            "logical_action_key": format_http_action_identity(key),
        }
        if policy == SURFACE_POLICY_HITL_REQUIRED:
            self.hitl_required_candidates.append(entry)
        elif policy == SURFACE_POLICY_BLOCKED_OR_HIGH_RISK:
            self.blocked_candidates.append(entry)
        else:
            self.review_recommended_candidates.append(entry)

    def _collect_legacy_candidate_urls(self, state: AgentState) -> list[str]:
        """state에 이미 기록된 발견 후보(surface expansion + attack surfaces)를 모은다.

        이 메서드는 새 요청을 만들지 않는다 — 이미 실행된 Action의 응답에서
        Response-driven Surface Expansion(프로젝트 지정 용어)이 추출해 둔
        결과만 읽는다. `ingest_expansion_candidates()`로 이미 공급된 URL과
        중복될 수 있으나, `_rank_candidates()`가 중복을 제거한다.
        """
        urls: list[str] = []
        seen: set[str] = set()
        get_endpoint_urls = {
            surface.url
            for surface in state.attack_surfaces
            if surface.endpoint is not None and surface.endpoint.method == "GET"
        }
        non_get_endpoint_urls = {
            surface.url
            for surface in state.attack_surfaces
            if surface.endpoint is not None and surface.endpoint.method != "GET"
        } - get_endpoint_urls

        for candidate in state.surface_expansion_candidates:
            url = candidate.discovered_url
            if url not in seen and url not in non_get_endpoint_urls:
                seen.add(url)
                urls.append(url)

        for surface in state.attack_surfaces:
            if surface.url not in seen and surface.url not in non_get_endpoint_urls:
                seen.add(surface.url)
                urls.append(surface.url)

        return urls

    def _make_get_proposal(
        self,
        url: str,
        reason: str,
        *,
        query_parameter_names: tuple[str, ...] = (),
    ) -> ActionProposal:
        proposal = ActionProposal(
            action_type="http_request",
            method="GET",
            url=url,
            query={name: "" for name in query_parameter_names},
            reason=reason,
            risk="low",
            may_modify_state=False,
        )
        proposal._logical_query_parameter_names = tuple(sorted(query_parameter_names))
        return proposal

    def _is_duplicate(
        self, state: AgentState, action_or_url: ActionProposal | str
    ) -> bool:
        action = (
            action_or_url
            if isinstance(action_or_url, ActionProposal)
            else self._make_get_proposal(action_or_url, "duplicate check")
        )
        return state.has_attempted(action) or state.has_observed(action)

    def is_eligible_for_auto_execution(self, action: ActionProposal) -> bool:
        """이 action이 open-ended auto_readonly 자동 실행 조건을 만족하는지 확인한다.

        Restraint Engine의 판단을 대체하지 않는다 — 추가 보조 확인용이다.
        """
        surface_type = classify_open_ended_surface_type(action.url)
        return is_open_ended_auto_execution_eligible(
            surface_type=surface_type,
            method=action.method,
            risk=action.risk,
            may_modify_state=action.may_modify_state,
        )

    def _target_hostname(self) -> str:
        return urlparse(self.target_url).hostname or ""
