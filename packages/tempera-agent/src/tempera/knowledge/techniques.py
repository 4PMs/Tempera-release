"""A small, generic catalog of publicly-known exploitation patterns, keyed by tag rather than by one
CVE or target: the same entry should be useful again on a different assessment that hits the same kind
of wall. The Planner consults this only when it is already stuck (see planner._context's
stalled_targets); it is never shown unconditionally, so it costs no tokens on a run that is not stuck.

Grow this catalog from real sessions: when a run gets stuck on a pattern that a human had to point out,
add the generalized lesson here (tagged by the vulnerability class or mechanism, not by the CVE id), so
the next run that hits the same kind of wall gets the hint automatically.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Technique:
    tags: tuple[str, ...]
    note: str


CATALOG: tuple[Technique, ...] = (
    Technique(
        tags=("wordpress", "ajax", "nopriv", "privilege", "privilege_escalation", "role", "capability"),
        note=(
            "WordPress wp_ajax_nopriv_* handlers run with no built-in capability check; a plugin's AJAX action is "
            "only safe if it manually calls current_user_can()/checks the caller's role before acting. If a REST "
            "route for the same feature returns 401/403, try the equivalent admin-ajax.php action unauthenticated "
            "(action=<plugin_action>) with parameters that would normally require admin capability (role, "
            "capability, user_id, option_name/option_value), and compare the response/state against an "
            "authenticated baseline for the same action."
        ),
    ),
    Technique(
        tags=("wordpress", "rest", "rest_api", "permission_callback", "401", "403"),
        note=(
            "A WP REST route answering OPTIONS 200 but rejecting the real method with 401/403 usually has a "
            "permission_callback that checks a nonce or capability, not an open route. The same underlying plugin "
            "action is often also wired to admin-ajax.php (wp_ajax_* / wp_ajax_nopriv_*), which uses a different, "
            "sometimes weaker auth check (nonce only, or none for the nopriv variant) — try that path instead of "
            "retrying the REST route with different headers."
        ),
    ),
    Technique(
        tags=("wordpress", "user_meta", "wp_capabilities", "privilege_escalation", "set_role"),
        note=(
            "Plugin-driven privilege escalation in WordPress commonly happens through an endpoint that updates "
            "user meta (wp_capabilities) or calls update_user_meta()/set_role() without checking the caller's own "
            "capability first. Any settings/update/registration endpoint that accepts user- or role-shaped fields "
            "(role, user_role, capabilities, is_admin, user_level) is worth probing with those fields set directly, "
            "even if the endpoint's stated purpose is unrelated to user management."
        ),
    ),
    Technique(
        tags=("idor", "object_reference", "id_parameter", "authorization"),
        note=(
            "An endpoint that accepts a numeric/opaque id (user_id, order_id, file_id) and returns different data "
            "for different ids, without checking that the id belongs to the caller, is an IDOR candidate: vary only "
            "the id across otherwise-identical requests (same auth state) and compare responses for data that "
            "should not be visible to the caller."
        ),
    ),
    Technique(
        tags=("ssrf", "outbound", "webhook", "callback_url", "import_url"),
        note=(
            "A feature that fetches a user-supplied URL server-side (import, webhook, avatar-by-URL, "
            "link-preview, PDF/screenshot generation) is a classic SSRF vector: point it at an internal address "
            "the assessment is allowed to use as a check (for example a service under the operator's own scope "
            "that will log the inbound hit) rather than guessing blindly at sensitive internal endpoints."
        ),
    ),
    Technique(
        tags=("file_upload", "arbitrary_file", "rce", "extension_filter"),
        note=(
            "An upload feature that filters by client-supplied MIME type or checks only the file extension can "
            "often be bypassed with a double extension, a null byte in older stacks, or a content-type mismatch; "
            "also check whether the upload path itself is web-reachable and whether the server executes the "
            "uploaded file's type at all before assuming upload equals code execution."
        ),
    ),
    Technique(
        tags=("graphql", "introspection", "batch", "rate_limit"),
        note=(
            "A GraphQL endpoint with introspection enabled reveals its full schema (query it directly rather than "
            "guessing field names); many GraphQL servers also apply rate limiting or auth per top-level query but "
            "not per item in a batched/aliased request, which can multiply a single request's effect."
        ),
    ),
)


def _normalize(text: str) -> str:
    return text.lower()


def search(query_text: str, *, limit: int = 2) -> list[dict]:
    """Catalog entries whose tags appear in `query_text` (case-insensitive substring match), best first.

    Pure local lookup: no network call, no model call, so a caller can run it on every stalled-target
    turn without worrying about cost or latency."""
    haystack = _normalize(query_text)
    scored = []
    for entry in CATALOG:
        score = sum(1 for tag in entry.tags if tag.replace("_", " ") in haystack or tag in haystack)
        if score:
            scored.append((score, entry))
    scored.sort(key=lambda pair: -pair[0])
    return [{"tags": list(entry.tags), "note": entry.note} for _score, entry in scored[:limit]]
