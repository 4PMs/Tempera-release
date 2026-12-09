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
    # These two are deliberately about *how to find out*, not about any one target: they apply whenever the
    # software is open-source and its parameter names or auth logic are unknown, regardless of which CVE,
    # plugin, or language is involved.
    Technique(
        tags=("open_source", "unknown_parameters", "parameter_names", "plugin", "package", "guessing"),
        note=(
            "Guessing an unauthenticated handler's parameter names from its outward behavior wastes attempts and "
            "can even hide a real vulnerability behind a 'required field missing' response. If the software is "
            "open-source (a WordPress/CMS plugin, an npm/PyPI package, anything with a public repository or "
            "package registry), its true parameter names and auth logic live in a public source file that is "
            "outside this assessment's approved target scope to fetch directly -- do not propose a request to an "
            "external host for it. Instead: exhaust what the target itself serves in scope first (a changelog, a "
            "readme, a sourcemap, a JS file that calls the same action and names its own fields), and when those "
            "run out, report to the operator that the handler's real parameters likely require reading this "
            "version's public source out-of-band, naming the plugin/package and version if known, rather than "
            "spending further in-scope attempts on guesses."
        ),
    ),
    Technique(
        tags=("missing_authorization", "nonce", "csrf_token", "sibling_endpoint", "asymmetry"),
        note=(
            "When one endpoint/action enforces an authorization or anti-forgery check (a nonce, a CSRF token, a "
            "capability check) and a closely related sibling action (the same feature's other half, such as "
            "register next to login, or update next to read) does not, that asymmetry is itself a strong signal: "
            "the unchecked sibling is often the actual vulnerable path, not the one that kept returning 401/403."
        ),
    ),
    Technique(
        tags=("wordpress", "ajax", "action_name", "nopriv", "0_response", "guessing"),
        note=(
            "admin-ajax.php answers an action it does not recognize with the literal body '0' -- that means the "
            "action name is wrong, not that the handler is protected or absent; do not conclude the plugin has no "
            "unauthenticated handler from a '0' alone, and do not give up after one or two guesses. Build the next "
            "guesses from evidence already in scope: the plugin's own established prefix (seen in its REST "
            "namespace, asset paths, or enqueued script handles) combined with the verb the assignment itself "
            "implies (a goal that says to create an account, log in, subscribe, import, or save data is telling "
            "you which verb to try -- register/signup/create_user, login, subscribe, import, save/update). Keep "
            "iterating different action names against the same in-scope admin-ajax.php URL; this is parameter "
            "guessing on an endpoint already in scope, not fetching the plugin's external source."
        ),
    ),
    Technique(
        tags=("wordpress", "ajax", "action_name", "field_name", "registration", "naming_convention"),
        note=(
            "Two guessing dimensions are independent and both need to be varied, not just one: the action name and "
            "the field names it reads. For the action name, plugins commonly insert a middle token between their "
            "prefix and the verb (prefix_ajax_verb, prefix_form_verb, prefix_submit_verb), not just prefix_verb -- "
            "try those infixes too before concluding a verb-shaped guess is exhausted. For the field names, do not "
            "assume a plugin's own registration/profile handler reuses WordPress core's own field names "
            "(user_login, user_pass, user_email, role): many third-party registration-form widgets instead prefix "
            "every field with their own short tag shared across the whole form (reg_name, reg_email, reg_password, "
            "reg_role is one such convention seen across several unrelated WordPress registration widgets, but any "
            "consistent short tag qualifies) rather than matching wp_insert_user's own argument names -- once an "
            "action name guess stops returning the dead baseline, re-run the field-name dimension with both the "
            "core names and a tag-prefixed set before moving to a different action name."
        ),
    ),
    Technique(
        tags=("field_name", "parameter_name", "validation_message", "oracle", "guessing"),
        note=(
            "Once a handler responds with its own validation message naming which fields are still missing or "
            "invalid, stop guessing whole field-name sets as one block -- that message is an oracle, and testing "
            "one candidate name at a time against it is strictly more informative than testing several names per "
            "request. Add or change exactly one candidate field name per attempt and compare the response: a named "
            "requirement that drops out of the message confirms that field's real name; one that stays refutes only "
            "that single candidate, regardless of how the other fields in the same request were named. This turns a "
            "combinatorial, all-at-once guess into a sequence of independent single-field tests grounded in the "
            "target's own feedback, and applies to any handler that reports what it still needs -- a missing-fields "
            "list, a per-field error array, a count of accepted keys -- not to one specific plugin or CVE."
        ),
    ),
    Technique(
        tags=("php", "jsp", "asp", "server_side_script", "source_disclosure", "action_name"),
        note=(
            "A GET to a server-executed script path (.php, .jsp, .aspx, ...) never returns that file's source: a "
            "correctly configured server executes it instead, so its *output* comes back, not its code. A 404/403 "
            "there means no route matched that path, not 'the source is unreadable' -- repeating this with "
            "different guessed filenames will not succeed, because source disclosure over plain HTTP is itself a "
            "separate, rarer misconfiguration (a backup/.bak/.swp file, a exposed .git/.svn directory, a debug "
            "endpoint), not the default outcome of guessing paths. To find an action's real name or parameters "
            "without the source, look at what the target itself already reveals: client-side JS/CSS that calls the "
            "same feature (data-action attributes, a localized script object, a form's field names), a sitemap or "
            "REST index, or the feature's own form markup on a page that uses it -- not further path guesses "
            "against the interpreter."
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
