"""Model usage of one Run: per-call records and the aggregate stored in run.json.

Only measured values are kept. A token count the provider did not report stays ``None`` and is left out of
sums; nothing is estimated. Cost is calculated only from rates the operator put in the config
(``pricing: {<model>: {input_per_million, output_per_million, cache_read_per_million}}``); there is no built-in
price table. A call whose model has no rates makes the cost incomplete, and the aggregate says so.

Records hold ids, counts and timings only: no prompt, response, header or key.
"""
from __future__ import annotations

import functools
import json
import math
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from typing import Any

from tempera.agents import ROLE_BY_USAGE_LABEL

TOKEN_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens",
              "cache_read_tokens", "cache_creation_tokens")
_RATE_KEYS = ("input_per_million", "output_per_million", "cache_read_per_million")


class TokenBudgetExceeded(RuntimeError):
    """A model call was refused before it reached the provider."""

    stop_reason = "token_budget_exhausted"


@dataclass(frozen=True)
class TokenReservation:
    reservation_id: int
    estimate: int
    max_output_tokens: int | None


def _int(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def normalize_usage(usage: Any) -> dict[str, int | None]:
    """Token counts under one set of names. Only documented provider fields are read; a missing one stays None.

    Chat Completions style: prompt_tokens / completion_tokens, DeepSeek cache hits in prompt_cache_hit_tokens, OpenAI cache hits
    in prompt_tokens_details.cached_tokens. Responses style: input_tokens / output_tokens with input_tokens_details.cached_tokens.
    Cached tokens are part of the prompt/input count in all of them.
    """
    usage = usage if isinstance(usage, dict) else {}

    def first(*values: Any) -> int | None:
        for value in values:
            if _int(value) is not None:
                return value
        return None

    def nested(key: str, inner: str) -> Any:
        value = usage.get(key)
        return value.get(inner) if isinstance(value, dict) else None

    return {
        "prompt_tokens": first(usage.get("prompt_tokens"), usage.get("input_tokens")),
        "completion_tokens": first(usage.get("completion_tokens"), usage.get("output_tokens")),
        "total_tokens": _int(usage.get("total_tokens")),
        "cache_read_tokens": first(usage.get("cache_read_tokens"), usage.get("prompt_cache_hit_tokens"),
                                   nested("prompt_tokens_details", "cached_tokens"),
                                   nested("input_tokens_details", "cached_tokens")),
        "cache_creation_tokens": first(usage.get("cache_creation_tokens"), usage.get("cache_creation_input_tokens")),
    }


def call_record(response: Any, *, agent: str, index: int, attempt: int, duration_sec: float,
                requested_model: str | None = None) -> dict[str, Any]:
    """One successful provider call. ``response.usage`` is read as the provider reported it."""
    usage = normalize_usage(getattr(response, "usage", None))
    record: dict[str, Any] = {
        "index": index, "agent": agent, "attempt": attempt, "ok": True,
        "provider": getattr(response, "provider", None), "model": getattr(response, "model", None),
        "requested_model": requested_model,
        **{key: usage[key] for key in TOKEN_KEYS},
        "finish_reason": getattr(response, "finish_reason", None),
        "duration_sec": round(duration_sec, 3), "latency_ms": round(duration_sec * 1000),
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if record["total_tokens"] is None and record["prompt_tokens"] is not None \
            and record["completion_tokens"] is not None:
        record["total_tokens"] = record["prompt_tokens"] + record["completion_tokens"]
    return record


def failed_call_record(model: Any, *, agent: str, index: int, attempt: int, duration_sec: float,
                       error: BaseException) -> dict[str, Any]:
    """A provider call that raised. Only the exception class is kept: its message may carry request details."""
    return {
        "index": index, "agent": agent, "attempt": attempt, "ok": False,
        "provider": getattr(model, "provider", None), "model": getattr(model, "model", None),
        "requested_model": getattr(model, "model", None),
        **{key: None for key in TOKEN_KEYS},
        "finish_reason": None, "duration_sec": round(duration_sec, 3), "latency_ms": round(duration_sec * 1000),
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "error": type(error).__name__,
    }


def _rates(entry: Any) -> dict[str, float] | None:
    if not isinstance(entry, dict):
        return None
    clean = {key: float(entry[key]) for key in _RATE_KEYS
             if isinstance(entry.get(key), (int, float)) and not isinstance(entry.get(key), bool) and entry[key] >= 0}
    return clean if "input_per_million" in clean and "output_per_million" in clean else None


def _peak_windows(raw: Any) -> tuple[tuple[int, int], ...] | None:
    if not isinstance(raw, list) or not raw:
        return None
    windows = []
    for item in raw:
        if (not isinstance(item, (list, tuple)) or len(item) != 2
                or any(type(x) is not int for x in item) or not 0 <= item[0] < item[1] <= 24):
            return None
        windows.append((item[0], item[1]))
    return tuple(windows)


def pricing_from_config(config: Any) -> dict[str, dict[str, Any]]:
    """Operator-supplied rates per model (the name the provider reports). Anything malformed is ignored, never guessed at.

    A flat entry has ``input_per_million``, ``output_per_million`` and optionally ``cache_read_per_million``. A scheduled entry has
    ``peak`` and ``off_peak`` rate sets plus ``peak_hours_utc`` (a list of [start, end) hours) and ``peak_weekdays_only``: the
    provider's own published schedule, copied by the operator. Public-holiday calendars are not applied.
    """
    raw = config.get("pricing") if isinstance(config, dict) else None
    if not isinstance(raw, dict):
        return {}
    rates: dict[str, dict[str, Any]] = {}
    for model, entry in raw.items():
        if not isinstance(model, str) or not isinstance(entry, dict):
            continue
        if "peak" in entry or "off_peak" in entry:
            peak, off_peak = _rates(entry.get("peak")), _rates(entry.get("off_peak"))
            windows = _peak_windows(entry.get("peak_hours_utc"))
            if peak and off_peak and windows:
                rates[model] = {"schedule": {"peak": peak, "off_peak": off_peak, "peak_hours_utc": windows,
                                             "weekdays_only": entry.get("peak_weekdays_only") is True}}
            continue
        flat = _rates(entry)
        if flat:
            rates[model] = flat
    return rates


def _rates_at(rates: dict[str, Any], at: Any) -> dict[str, float] | None:
    """The rate set that applied when the call was made, or None when that cannot be told (never guessed)."""
    schedule = rates.get("schedule")
    if schedule is None:
        return rates
    try:
        moment = datetime.fromisoformat(at).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None
    weekday = moment.weekday() < 5
    in_window = any(start <= moment.hour < end for start, end in schedule["peak_hours_utc"])
    peak = in_window and (weekday or not schedule["weekdays_only"])
    return schedule["peak" if peak else "off_peak"]


def _cost(call: dict[str, Any], rates: dict[str, Any]) -> float | None:
    prompt, completion = call.get("prompt_tokens"), call.get("completion_tokens")
    if prompt is None or completion is None:
        return None
    rates = _rates_at(rates, call.get("at"))
    if rates is None:
        return None
    cached = call.get("cache_read_tokens") or 0
    cache_rate = rates.get("cache_read_per_million")
    # prompt_tokens includes cached tokens; they are billed at the cache rate only when one was given.
    if cache_rate is not None and cached <= prompt:
        input_cost = (prompt - cached) * rates["input_per_million"] + cached * cache_rate
    else:
        input_cost = prompt * rates["input_per_million"]
    return (input_cost + completion * rates["output_per_million"]) / 1_000_000


def _sum(values: list[int | None]) -> int | None:
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def _totals(calls: list[dict[str, Any]], pricing: dict[str, dict[str, float]]) -> dict[str, Any]:
    totals: dict[str, Any] = {key: _sum([call.get(key) for call in calls]) for key in TOKEN_KEYS}
    totals["calls"] = len(calls)
    totals["failed_calls"] = sum(1 for call in calls if call.get("ok") is False)
    # A call that succeeded but reported no token counts: it happened, its size is unknown.
    totals["unmeasured_calls"] = sum(1 for call in calls
                                     if call.get("ok") is not False and call.get("total_tokens") is None)
    totals["retries"] = sum(1 for call in calls if (call.get("attempt") or 0) > 0)
    costs = [(_cost(call, pricing[call["model"]]) if call.get("model") in pricing else None) for call in calls]
    known = [cost for cost in costs if cost is not None]
    totals["cost_usd"] = round(sum(known), 6) if known else None
    totals["cost_complete"] = bool(calls) and len(known) == len(calls)
    scheduled = any("schedule" in pricing[call["model"]] for call in calls if call.get("model") in pricing)
    totals["cost_basis"] = ("operator_rate_schedule" if scheduled else "operator_rates") if known else None
    # Public-holiday calendars are not applied to a peak/off-peak schedule, so a call made on a holiday may be priced too high.
    totals["cost_notes"] = (["public_holidays_not_applied"]
                            if known and any(s.get("weekdays_only") for s in
                                             (pricing[c["model"]].get("schedule", {}) for c in calls if c.get("model") in pricing))
                            else [])
    return totals


def summarize(calls: list[dict[str, Any]], *, pricing: dict[str, dict[str, float]] | None = None,
              budget: Any = None, resumed: bool = False, prior_unavailable: bool = False,
              avoided: dict[str, int] | None = None,
              budget_state: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run-wide totals, the same totals per agent, and the models that actually answered.

    ``completeness`` is "partial" (with the reasons) when a total may be short: calls without token counts, failed calls (what
    they cost is unknown), or a resumed Run whose earlier sessions could not be read. A partial total is a lower bound.
    """
    pricing = pricing or {}
    models = sorted({call["model"] for call in calls if isinstance(call.get("model"), str)})
    providers = sorted({call["provider"] for call in calls if isinstance(call.get("provider"), str)})
    agents = sorted({str(call.get("agent") or "planner") for call in calls})
    totals = _totals(calls, pricing)
    reasons = [name for name, present in (
        ("calls_without_token_counts", totals["unmeasured_calls"] > 0),
        ("failed_calls_cost_unknown", totals["failed_calls"] > 0),
        ("earlier_sessions_unavailable", prior_unavailable),
    ) if present]
    return {
        **totals,
        "avoided_calls": dict(avoided or {}),
        "completeness": "partial" if reasons else "complete",
        "partial_reasons": reasons,
        "sessions": len({call.get("session") or 1 for call in calls}) if calls else 0,
        # run.json keeps the aggregate without the per-call list, so the count needs a key of its own.
        "calls_total": len(calls),
        "models": models,
        "model": models[0] if len(models) == 1 else None,
        "provider": providers[0] if len(providers) == 1 else None,
        "by_agent": {agent: _totals([call for call in calls if str(call.get("agent") or "planner") == agent], pricing)
                     for agent in agents},
        # The same calls grouped by Agent role (strategy / pentest / verification); guard components stay out.
        "by_role": {role: _totals([call for call in calls
                                   if ROLE_BY_USAGE_LABEL.get(str(call.get("agent") or "planner")) == role], pricing)
                    for role in sorted({ROLE_BY_USAGE_LABEL[a] for a in agents if a in ROLE_BY_USAGE_LABEL})},
        "budget": budget,
        "budget_state": dict(budget_state or {}),
        # "session": only the final session is known (resumed, and the earlier ones could not be read).
        "scope": "session" if (resumed and prior_unavailable) else "run",
    }


class RunClock:
    """Wall-clock start/end for the report and a monotonic duration for the length."""

    def __init__(self) -> None:
        self.started_at = datetime.now(timezone.utc)
        self._start = monotonic()

    def stop(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at.isoformat(timespec="seconds"),
            "ended_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "duration_sec": round(monotonic() - self._start, 3),
        }


class UsageLog:
    """Model calls made outside the planner (reviewers, the approval judge, the response screener) for one Run.

    Same call records the planner writes, so one aggregate covers every path. Thread-safe: workers run concurrently.
    """

    def __init__(self, budget: int | None = None) -> None:
        if budget is not None and (isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0):
            raise ValueError("run_token_budget must be a positive integer")
        self.calls: list[dict[str, Any]] = []
        self.avoided: dict[str, int] = {}
        self.budget = budget
        self._budget_used = 0
        self._budget_reserved = 0
        self._budget_estimated = 0
        self._budget_next_id = 1
        self._reservations: dict[int, int] = {}
        self._reservation_weights: dict[int, int] = {}
        # Characters of request per input token that a reservation assumes. It starts at 3.0 (a JSON or English prompt measured 3.5 against
        # DeepSeek's own count) and only ever goes down: a call whose provider-reported input tokens show a denser request lowers it, so
        # one denser request cannot be under-reserved twice.
        self._chars_per_token = self.DEFAULT_CHARS_PER_TOKEN
        self._budget_exhausted = False
        self._lock = threading.Lock()

    DEFAULT_CHARS_PER_TOKEN = 3.0

    @staticmethod
    def _request_size(request: Any) -> int:
        try:
            encoded = json.dumps(request, ensure_ascii=False, default=str, separators=(",", ":"))
        except (TypeError, ValueError):
            encoded = str(request)
        return max(1, len(encoded))

    @staticmethod
    def _request_weight(request: Any) -> int:
        """The request's size with each non-ASCII character counted three times, so that at the default ratio it is one token.

        Counting one token for every character reserved about 3.5 times what an English or JSON prompt costs, and a Run could be refused
        a model call with most of its budget unspent. Characters outside ASCII (Korean, for one) are not cheaper than one token each,
        so each keeps one token, as before; only the ASCII characters (about a third of a token each) are estimated lower."""
        try:
            encoded = json.dumps(request, ensure_ascii=False, default=str, separators=(",", ":"))
        except (TypeError, ValueError):
            encoded = str(request)
        non_ascii = len(encoded) - len(encoded.encode("ascii", "ignore"))
        return max(1, len(encoded) + 2 * non_ascii)

    def reserve_request(self, request: Any, *, requested_output_tokens: Any = None,
                        default_output_tokens: int = 1024) -> TokenReservation:
        """Atomically reserve an estimated input plus bounded output allowance."""
        requested = requested_output_tokens if type(requested_output_tokens) is int else default_output_tokens
        if requested <= 0:
            requested = default_output_tokens
        if self.budget is None:
            return TokenReservation(0, 0, None)
        weight = self._request_weight(request)
        with self._lock:
            input_estimate = max(1, math.ceil(weight / self._chars_per_token))
            remaining = self.budget - self._budget_used - self._budget_reserved
            max_output = min(requested, remaining - input_estimate)
            if max_output < 1:
                self._budget_exhausted = True
                raise TokenBudgetExceeded("run token budget exhausted before provider call")
            estimate = input_estimate + max_output
            reservation_id = self._budget_next_id
            self._budget_next_id += 1
            self._reservations[reservation_id] = estimate
            self._reservation_weights[reservation_id] = weight
            self._budget_reserved += estimate
            return TokenReservation(reservation_id, estimate, max_output)

    def settle_request(self, reservation: TokenReservation, usage: Any = None) -> None:
        if reservation.reservation_id == 0 or self.budget is None:
            return
        normalized = normalize_usage(usage)
        actual = normalized.get("total_tokens")
        if actual is None and normalized.get("prompt_tokens") is not None and normalized.get("completion_tokens") is not None:
            actual = normalized["prompt_tokens"] + normalized["completion_tokens"]
        with self._lock:
            estimate = self._reservations.pop(reservation.reservation_id, reservation.estimate)
            weight = self._reservation_weights.pop(reservation.reservation_id, None)
            prompt_tokens = normalized.get("prompt_tokens")
            if weight and type(prompt_tokens) is int and prompt_tokens > 0:
                # the provider's own input count replaces the guess for what comes next, and never raises the ratio
                self._chars_per_token = max(1.0, min(self._chars_per_token, weight / prompt_tokens))
            self._budget_reserved = max(0, self._budget_reserved - estimate)
            charge = actual if type(actual) is int and actual >= 0 else estimate
            self._budget_used += charge
            if actual is None:
                self._budget_estimated += estimate
            if self._budget_used >= self.budget:
                self._budget_exhausted = True

    def budget_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "configured": self.budget,
                "used": self._budget_used,
                "reserved": self._budget_reserved,
                "estimated_used": self._budget_estimated,
                "remaining": None if self.budget is None else max(0, self.budget - self._budget_used - self._budget_reserved),
                "exhausted": self._budget_exhausted,
            }

    def note_avoided(self, agent: str) -> None:
        """A model call that was not made because the identical request had already been answered in this Run."""
        with self._lock:
            self.avoided[agent] = self.avoided.get(agent, 0) + 1

    def _add(self, record: dict[str, Any]) -> None:
        with self._lock:
            record["index"] = len(self.calls)
            self.calls.append(record)

    def record_response(self, response: Any, *, agent: str, attempt: int = 0, duration_sec: float = 0.0,
                        requested_model: str | None = None) -> None:
        self._add(call_record(response, agent=agent, index=0, attempt=attempt, duration_sec=duration_sec,
                              requested_model=requested_model))

    def record_failure(self, model: Any, *, agent: str, error: BaseException, attempt: int = 0,
                       duration_sec: float = 0.0) -> None:
        self._add(failed_call_record(model, agent=agent, index=0, attempt=attempt, duration_sec=duration_sec,
                                     error=error))

    def record_raw(self, *, agent: str, provider: str | None, model: str | None, usage: Any,
                   duration_sec: float = 0.0, attempt: int = 0) -> None:
        """A call made over plain HTTP: ``usage`` is the usage object the provider sent (None when it sent none)."""
        self._add(call_record(SimpleNamespace(usage=usage, provider=provider, model=model, finish_reason=None),
                              agent=agent, index=0, attempt=attempt, duration_sec=duration_sec))


class MeteredProvider:
    """Wraps a provider so every generate()/generate_messages() call lands in a UsageLog under one agent name.

    generate keeps the wrapped signature, so callers that inspect it (thinking, timeout_seconds, tools) behave as before.
    """

    def __init__(self, provider: Any, log: UsageLog, agent: str) -> None:
        self._provider, self._log, self._agent = provider, log, agent
        for name in ("generate", "generate_messages"):
            method = getattr(provider, name, None)
            if method is not None:
                setattr(self, name, self._metered(method))

    def _metered(self, method: Any) -> Any:
        @functools.wraps(method)
        def call(*args: Any, **kwargs: Any) -> Any:
            started = monotonic()
            try:
                response = method(*args, **kwargs)
            except Exception as exc:
                self._log.record_failure(self._provider, agent=self._agent, error=exc,
                                         duration_sec=monotonic() - started)
                raise
            self._log.record_response(response, agent=self._agent, duration_sec=monotonic() - started,
                                      requested_model=getattr(self._provider, "model", None))
            return response
        return call

    def __getattr__(self, name: str) -> Any:
        return getattr(self._provider, name)


class BudgetedProvider:
    """Reserve a shared Run token budget before delegating to a provider."""

    def __init__(self, provider: Any, log: UsageLog, *, max_output_tokens: int | None = None,
                 temperature: float | None = None, seed: int | None = None) -> None:
        self._provider, self._log = provider, log
        self._max_output_tokens = max_output_tokens
        self._temperature = temperature
        self._seed = seed
        for name in ("generate", "generate_messages"):
            method = getattr(provider, name, None)
            if method is not None:
                setattr(self, name, self._budgeted(method))

    def _budgeted(self, method: Any) -> Any:
        @functools.wraps(method)
        def call(*args: Any, **kwargs: Any) -> Any:
            call_kwargs = dict(kwargs)
            if (type(self._max_output_tokens) is int and self._max_output_tokens > 0
                    and (type(call_kwargs.get("max_tokens")) is not int
                         or call_kwargs["max_tokens"] > self._max_output_tokens)):
                call_kwargs["max_tokens"] = self._max_output_tokens
            if self._temperature is not None and "temperature" not in call_kwargs:
                call_kwargs["temperature"] = self._temperature
            if self._seed is not None and "seed" not in call_kwargs:
                call_kwargs["seed"] = self._seed
            reservation = self._log.reserve_request(
                {"args": args, "kwargs": call_kwargs},
                requested_output_tokens=call_kwargs.get("max_tokens"),
            )
            if reservation.max_output_tokens is not None:
                call_kwargs["max_tokens"] = reservation.max_output_tokens
            try:
                response = method(*args, **call_kwargs)
            except Exception:
                self._log.settle_request(reservation)
                raise
            self._log.settle_request(reservation, getattr(response, "usage", None))
            return response
        return call

    def __getattr__(self, name: str) -> Any:
        return getattr(self._provider, name)


def combine_sessions(earlier: list[dict[str, Any]], *current_groups: Any) -> list[dict[str, Any]]:
    """Earlier sessions' calls followed by this session's (planner and the other paths), numbered once for the whole Run.

    Each call keeps the session it was made in; this session is the one after the latest earlier one.
    """
    session = max((call.get("session") or 1 for call in earlier), default=0) + 1
    now = [{**call, "session": session} for group in current_groups for call in group]
    return [{**call, "index": index} for index, call in enumerate((*earlier, *now))]


def prior_calls(run_dir: Path) -> tuple[list[dict[str, Any]], bool]:
    """(calls from earlier sessions of this Run, whether they were unavailable).

    Earlier sessions are read from the Run's report.json. A readable report with no usage means those sessions made no model
    calls; a report that cannot be read means we do not know.
    """
    path = Path(run_dir) / "report.json"
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], True
    if not isinstance(report, dict):
        return [], True
    usage = report.get("usage")
    if usage is None:
        return [], False
    calls = usage.get("calls") if isinstance(usage, dict) else None
    if not isinstance(calls, list) or not all(isinstance(call, dict) for call in calls):
        return [], True
    return calls, False
