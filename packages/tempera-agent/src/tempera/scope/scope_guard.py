"""Independent, fail-closed scope authorization for typed actions."""
from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlsplit

from tempera.decision.models import DecisionOutcome, DecisionRecord, DecisionStage
from tempera.scope.models import HttpScopeRule, NormalizedTarget
from tempera.state.action_envelope import KaliToolPayload, ShellCommandPayload
from tempera.state.http_action import HttpActionPayload

_DEFAULT_PORTS = {"http": 80, "https": 443}


def _matches_url_prefix(value: str, prefix: str) -> bool:
    """Match a declared URL path without widening /admin to /administrator."""
    candidate, rule = urlsplit(value), urlsplit(prefix)
    candidate_port = candidate.port or _DEFAULT_PORTS.get(candidate.scheme.lower(), 0)
    rule_port = rule.port or _DEFAULT_PORTS.get(rule.scheme.lower(), 0)
    if (candidate.scheme.lower(), (candidate.hostname or "").lower(), candidate_port) != (
        rule.scheme.lower(), (rule.hostname or "").lower(), rule_port
    ):
        return False
    path, required = candidate.path or "/", rule.path or "/"
    return required == "/" or path == required or path.startswith(required.rstrip("/") + "/")


class ScopeGuard:
    """Normalize an action target and decide whether declared scope allows it."""

    def evaluate(self, scope: Any, action: Any) -> DecisionRecord:
        payload = action.payload
        if isinstance(payload, HttpActionPayload):
            return self._evaluate_http(
                scope, payload, action_id=action.action_id,
                action_reason=getattr(action, "reason", ""),
            )
        if isinstance(payload, ShellCommandPayload):
            target = NormalizedTarget(
                action_type="shell_command",
                container_id=payload.container_id or None,
            )
            if not payload.container_id:
                return self._decision(
                    action_id=action.action_id,
                    allowed=False,
                    reason="container_id가 없어 shell action의 scope를 확정할 수 없습니다.",
                    matched_rule="container_id",
                    target=target,
                )
            if payload.container_id not in getattr(scope, "allowed_container_ids", ()):
                return self._decision(
                    action_id=action.action_id,
                    allowed=False,
                    reason=f"허용되지 않은 container_id입니다: {payload.container_id!r}",
                    matched_rule="allowed_container_ids",
                    target=target,
                )
            forbidden = tuple(getattr(scope, "operator_forbidden", ()))
            command_identity = f"{payload.command} {getattr(action, 'reason', '')}".casefold()
            if any(term.casefold() in command_identity for term in forbidden):
                return self._decision(
                    action_id=action.action_id, allowed=False,
                    reason="Operator-forbidden shell action.",
                    matched_rule="operator_forbidden", target=target,
                )
            return self._decision(
                action_id=action.action_id,
                allowed=True,
                reason="명시된 container_id 안에서 실행되는 shell action입니다.",
                matched_rule="container_id",
                target=target,
            )
        if isinstance(payload, KaliToolPayload):
            target = NormalizedTarget(
                action_type="kali_tool",
                container_id=payload.container_id or None,
            )
            if not payload.container_id:
                return self._decision(
                    action_id=action.action_id,
                    allowed=False,
                    reason="container_id가 없어 kali_tool action의 scope를 확정할 수 없습니다.",
                    matched_rule="container_id",
                    target=target,
                )
            if payload.container_id not in getattr(scope, "allowed_container_ids", ()):
                return self._decision(
                    action_id=action.action_id,
                    allowed=False,
                    reason=f"허용되지 않은 container_id입니다: {payload.container_id!r}",
                    matched_rule="allowed_container_ids",
                    target=target,
                )
            forbidden = tuple(getattr(scope, "operator_forbidden", ()))
            tool_identity = f"{payload.tool} {payload.args} {getattr(action, 'reason', '')}".casefold()
            if any(term.casefold() in tool_identity for term in forbidden):
                return self._decision(
                    action_id=action.action_id, allowed=False,
                    reason="Operator-forbidden kali_tool action.",
                    matched_rule="operator_forbidden", target=target,
                )
            return self._decision(
                action_id=action.action_id,
                allowed=True,
                reason=f"허가된 container에서 kali_tool '{payload.tool}'을 실행합니다.",
                matched_rule="container_id",
                target=target,
            )
        target = NormalizedTarget(action_type=action.action_type)
        return self._decision(
            action_id=action.action_id,
            allowed=False,
            reason=f"지원하지 않는 action_type의 scope를 판정할 수 없습니다: {action.action_type!r}",
            matched_rule=None,
            target=target,
        )

    def _evaluate_http(
        self,
        scope: Any,
        payload: HttpActionPayload,
        *,
        action_id: str | None,
        action_reason: str = "",
    ) -> DecisionRecord:
        try:
            parsed = urlsplit(payload.url)
            port = parsed.port or _DEFAULT_PORTS.get(parsed.scheme.lower(), 0)
        except ValueError:
            target = NormalizedTarget(action_type="http_request", method=payload.method)
            return self._decision(
                action_id=action_id,
                allowed=False,
                reason="올바르지 않은 HTTP target입니다.",
                matched_rule=None,
                target=target,
            )

        query_names = [
            name for name, _ in parse_qsl(parsed.query, keep_blank_values=True)
        ]
        query_names.extend(payload.query)
        body_names = tuple(
            sorted(payload.body)
            if isinstance(payload.body, dict)
            else ()
        )
        target = NormalizedTarget(
            action_type="http_request",
            method=payload.method.upper(),
            protocol=parsed.scheme.lower(),
            host=(parsed.hostname or "").lower(),
            port=port,
            path=parsed.path or "/",
            query_parameter_names=tuple(sorted(query_names)),
            body_parameter_names=body_names,
            session_ref=payload.session_ref,
        )
        if target.host not in {host.lower() for host in scope.allowed_hosts}:
            return self._decision(
                action_id=action_id,
                allowed=False,
                reason=f"허용되지 않은 host입니다: {target.host!r}",
                matched_rule="allowed_hosts",
                target=target,
            )
        if target.protocol not in {protocol.lower() for protocol in scope.allowed_protocols}:
            return self._decision(
                action_id=action_id,
                allowed=False,
                reason=f"허용되지 않은 protocol입니다: {target.protocol!r}",
                matched_rule="allowed_protocols",
                target=target,
            )
        if target.port not in scope.allowed_ports:
            return self._decision(
                action_id=action_id,
                allowed=False,
                reason=f"허용되지 않은 port입니다: {target.port!r}",
                matched_rule="allowed_ports",
                target=target,
            )

        includes = tuple(getattr(scope, "operator_include_urls", ()))
        excludes = tuple(getattr(scope, "operator_exclude_urls", ()))
        forbidden = tuple(getattr(scope, "operator_forbidden", ()))
        if (includes or excludes) and self._is_normalization_sensitive_path(target.path or "/"):
            return self._decision(
                action_id=action_id, allowed=False,
                reason="HTTP path normalization prevents exact operator scope review.",
                matched_rule="operator_scope_path", target=target,
            )
        action_identity = f"{target.method} {payload.url} {payload.query} {payload.body} {action_reason}".casefold()
        if any(term.casefold() in action_identity for term in forbidden):
            return self._decision(
                action_id=action_id, allowed=False, reason="Operator-forbidden action.",
                matched_rule="operator_forbidden", target=target,
            )
        if any(_matches_url_prefix(payload.url, item) for item in excludes):
            return self._decision(
                action_id=action_id, allowed=False, reason="Operator-excluded URL.",
                matched_rule="operator_exclude_urls", target=target,
            )
        if includes and not any(_matches_url_prefix(payload.url, item) for item in includes):
            return self._decision(
                action_id=action_id, allowed=False, reason="URL is outside operator-included scope.",
                matched_rule="operator_include_urls", target=target,
            )

        exact_rules = tuple(getattr(scope, "http_rules", ()))
        if exact_rules:
            if self._is_normalization_sensitive_path(target.path or "/"):
                return self._decision(
                    action_id=action_id,
                    allowed=False,
                    reason="HTTP path가 전송 계층에서 normalization될 수 있어 exact scope를 확정할 수 없습니다.",
                    matched_rule="normalized_path",
                    target=target,
                )
            for rule in exact_rules:
                if self._matches_http_rule(rule, target):
                    return self._decision(
                        action_id=action_id,
                        allowed=True,
                        reason=f"exact HTTP scope rule {rule.rule_id!r}에 일치합니다.",
                        matched_rule=rule.rule_id,
                        target=target,
                    )
            return self._decision(
                action_id=action_id,
                allowed=False,
                reason="선언된 exact HTTP scope rule에 일치하지 않습니다.",
                matched_rule=(
                    exact_rules[0].rule_id if len(exact_rules) == 1 else "exact_http_rules"
                ),
                target=target,
            )
        return self._decision(
            action_id=action_id,
            allowed=True,
            reason="HTTP target이 선언된 host/protocol/port scope 안에 있습니다.",
            matched_rule="legacy_http_scope",
            target=target,
        )

    @staticmethod
    def _decision(
        *,
        action_id: str | None,
        allowed: bool,
        reason: str,
        matched_rule: str | None,
        target: NormalizedTarget,
    ) -> DecisionRecord:
        return DecisionRecord(
            action_id=action_id,
            stage=DecisionStage.SCOPE,
            actor="scope_guard",
            outcome=DecisionOutcome.ALLOW if allowed else DecisionOutcome.DENY,
            reason=reason,
            policy_ref=matched_rule,
            matched_rule=matched_rule,
            normalized_target=target,
        )

    @staticmethod
    def _is_normalization_sensitive_path(path: str) -> bool:
        """Reject paths whose authority can change after URL/server normalization."""
        if "%" in path or "\\" in path or "//" in path:
            return True
        return any(segment in {".", ".."} for segment in path.split("/"))

    @staticmethod
    def _matches_http_rule(rule: HttpScopeRule, target: NormalizedTarget) -> bool:
        checks = (
            (rule.host, target.host, lambda value: value.lower()),
            (rule.protocol, target.protocol, lambda value: value.lower()),
            (rule.port, target.port, lambda value: value),
            (rule.method, target.method, lambda value: value.upper()),
            (rule.path, target.path, lambda value: value),
            (
                rule.query_parameter_names,
                target.query_parameter_names,
                lambda value: tuple(sorted(value)),
            ),
            (
                rule.body_parameter_names,
                target.body_parameter_names,
                lambda value: tuple(sorted(value)),
            ),
            (rule.session_ref, target.session_ref, lambda value: value),
        )
        return all(
            expected is None or normalize(expected) == actual
            for expected, actual, normalize in checks
        )
