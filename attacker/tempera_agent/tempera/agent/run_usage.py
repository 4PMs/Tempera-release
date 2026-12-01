"""Model usage of one Run: per-call records and the aggregate stored in run.json.

Only measured values are kept. A token count the provider did not report stays ``None`` and is left out of
sums; nothing is estimated. Cost is calculated only from rates the operator put in the config
(``pricing: {<model>: {input_per_million, output_per_million, cache_read_per_million}}``); there is no built-in
price table. A call whose model has no rates makes the cost incomplete, and the aggregate says so.

Records hold ids, counts and timings only: no prompt, response, header or key.
"""
from __future__ import annotations

from datetime import datetime, timezone
from time import monotonic
from typing import Any

TOKEN_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens",
              "cache_read_tokens", "cache_creation_tokens")
_RATE_KEYS = ("input_per_million", "output_per_million", "cache_read_per_million")


def _int(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def call_record(response: Any, *, agent: str, index: int, attempt: int, duration_sec: float) -> dict[str, Any]:
    """One successful provider call. ``response.usage`` is read as the provider reported it."""
    usage = getattr(response, "usage", None)
    usage = usage if isinstance(usage, dict) else {}
    record: dict[str, Any] = {
        "index": index, "agent": agent, "attempt": attempt, "ok": True,
        "provider": getattr(response, "provider", None), "model": getattr(response, "model", None),
        **{key: _int(usage.get(key)) for key in TOKEN_KEYS},
        "finish_reason": getattr(response, "finish_reason", None),
        "duration_sec": round(duration_sec, 3), "latency_ms": round(duration_sec * 1000),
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
        "provider": None, "model": getattr(model, "model", None),
        **{key: None for key in TOKEN_KEYS},
        "finish_reason": None, "duration_sec": round(duration_sec, 3), "latency_ms": round(duration_sec * 1000),
        "error": type(error).__name__,
    }


def pricing_from_config(config: Any) -> dict[str, dict[str, float]]:
    """Operator-supplied rates per model. Anything malformed is ignored rather than guessed at."""
    raw = config.get("pricing") if isinstance(config, dict) else None
    if not isinstance(raw, dict):
        return {}
    rates: dict[str, dict[str, float]] = {}
    for model, entry in raw.items():
        if not isinstance(model, str) or not isinstance(entry, dict):
            continue
        clean = {key: float(entry[key]) for key in _RATE_KEYS
                 if isinstance(entry.get(key), (int, float)) and not isinstance(entry.get(key), bool)
                 and entry[key] >= 0}
        if "input_per_million" in clean and "output_per_million" in clean:
            rates[model] = clean
    return rates


def _cost(call: dict[str, Any], rates: dict[str, float]) -> float | None:
    prompt, completion = call.get("prompt_tokens"), call.get("completion_tokens")
    if prompt is None or completion is None:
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
    totals["retries"] = sum(1 for call in calls if (call.get("attempt") or 0) > 0)
    costs = [(_cost(call, pricing[call["model"]]) if call.get("model") in pricing else None) for call in calls]
    known = [cost for cost in costs if cost is not None]
    totals["cost_usd"] = round(sum(known), 6) if known else None
    totals["cost_complete"] = bool(calls) and len(known) == len(calls)
    totals["cost_basis"] = "operator_rates" if known else None
    return totals


def summarize(calls: list[dict[str, Any]], *, pricing: dict[str, dict[str, float]] | None = None,
              budget: Any = None, resumed: bool = False) -> dict[str, Any]:
    """Run-wide totals, the same totals per agent, and the models that actually answered."""
    pricing = pricing or {}
    models = sorted({call["model"] for call in calls if isinstance(call.get("model"), str)})
    providers = sorted({call["provider"] for call in calls if isinstance(call.get("provider"), str)})
    agents = sorted({str(call.get("agent") or "planner") for call in calls})
    return {
        **_totals(calls, pricing),
        # run.json keeps the aggregate without the per-call list, so the count needs a key of its own.
        "calls_total": len(calls),
        "models": models,
        "model": models[0] if len(models) == 1 else None,
        "provider": providers[0] if len(providers) == 1 else None,
        "by_agent": {agent: _totals([call for call in calls if str(call.get("agent") or "planner") == agent], pricing)
                     for agent in agents},
        "budget": budget,
        # After a resume only the calls of the final session are known.
        "scope": "session" if resumed else "run",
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
