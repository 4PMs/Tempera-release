"""Source-backed trend leads matched against an explicit asset inventory.

Ports hunting/trend_match.go's match semantics. A match is a lead, not proof
that an asset has a vulnerable version or was attacked.
"""
from __future__ import annotations

import json
import re
from copy import deepcopy
from datetime import datetime

from tempera_defense.investigation import match_path, match_target

_GENERIC = {"software", "product", "products", "multiple", "unknown", "server",
            "service", "web", "http", "https"}


def _words(value: str) -> list[str]:
    return re.findall(r"[^\W_]+", value.lower(), flags=re.UNICODE)


def _has_words(haystack: list[str], needle: list[str]) -> bool:
    return bool(needle) and any(haystack[i:i + len(needle)] == needle
                                for i in range(len(haystack) - len(needle) + 1))


def _useful(words: list[str]) -> bool:
    return bool(words) and len("".join(words)) >= 3 and not (
        len(words) == 1 and words[0] in _GENERIC)


def _technology_name(value: str) -> list[str]:
    result = []
    for word in _words(value):
        if len(result) >= 4 or word[0].isdigit():
            break
        result.append(word)
    return result if _useful(result) else []


def match_trends(reports: list[dict], assets: list[dict]) -> list[dict]:
    """Decorate trend reports at read time, preserving the supplied order otherwise."""
    if not isinstance(reports, list) or len(reports) > 500 or not isinstance(assets, list) or len(assets) > 5000:
        raise ValueError("trend inventory is invalid or exceeds limits")
    output = []
    for report in reports:
        if not isinstance(report, dict) or not isinstance(report.get("title"), str):
            raise TypeError("trend report requires a title")
        if report.get("kind") not in ("news", "kev") or not isinstance(report.get("product", ""), str):
            raise ValueError("trend report kind or product is invalid")
        matches = []
        for asset in assets:
            if not isinstance(asset, dict) or not isinstance(asset.get("id"), (str, int)):
                raise TypeError("asset ID is required")
            technologies = asset.get("technologies", [])
            if not isinstance(technologies, list) or not all(isinstance(x, str) for x in technologies):
                raise ValueError("asset technologies must be strings")
            app_name = asset.get("app_name", "")
            if not isinstance(app_name, str):
                raise TypeError("asset app_name must be a string")
            for observed in [*technologies, app_name]:
                if not observed:
                    continue
                basis = ""
                product = report.get("product", "")
                if product:
                    words = _words(product)
                    if _useful(words) and _has_words(_words(observed), words):
                        basis = "kev_product"
                elif report["kind"] == "news":
                    name = _technology_name(observed)
                    if _has_words(_words(report["title"]), name):
                        basis = "headline_technology"
                if basis:
                    matches.append({"asset_id": str(asset["id"]),
                                    "label": str(asset.get("label", ""))[:160],
                                    "target": str(asset.get("target", ""))[:160],
                                    "observed": observed[:160], "basis": basis,
                                    "last_seen": asset.get("last_seen")})
                    break
        row = deepcopy(report)
        row["asset_matches"] = matches[:5]
        row["asset_match_count"] = len(matches)
        output.append(row)
    return sorted(output, key=lambda row: row["asset_match_count"] == 0)


def _present(event: dict, field: str) -> bool:
    value = event.get(field)
    if value is None:
        try:
            raw = json.loads(event.get("raw", ""))
        except ValueError:
            return False
        value = raw
        for part in field.split("."):
            if not isinstance(value, dict) or part not in value:
                return False
            value = value[part]
    return (isinstance(value, str) and bool(value.strip())
            or isinstance(value, (bool, int, float)))


def verify_hunt(collection: dict, design: dict) -> dict:
    """Verify stage claims against retained Splunk events and coverage flags."""
    if (not isinstance(collection, dict) or collection.get("source_kind") != "splunk"
            or not isinstance(collection.get("events"), list)
            or not isinstance(collection.get("scope"), dict)
            or not isinstance(design, dict) or not isinstance(design.get("stages"), list)
            or not 1 <= len(design["stages"]) <= 4):
        raise ValueError("hunt needs a Splunk collection and 1 to 4 stages")
    scope = collection["scope"]
    try:
        start = datetime.fromisoformat(scope["start"])
        end = datetime.fromisoformat(scope["end"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("hunt collection scope is invalid") from None
    if start.tzinfo is None or end.tzinfo is None or end <= start:
        raise ValueError("hunt collection time range is invalid")
    refs = {}
    integrity_issue = False
    for event in collection["events"]:
        if not isinstance(event, dict) or not isinstance(event.get("ref"), str):
            integrity_issue = True
            continue
        try:
            timestamp = datetime.fromisoformat(event["timestamp"])
        except (KeyError, TypeError, ValueError):
            integrity_issue = True
            continue
        if (timestamp.tzinfo is None or not start <= timestamp < end
                or not event.get("raw") or len(event["raw"].encode()) > 128 << 10
                or not match_target(event.get("target", ""), scope.get("target", ""))
                or scope.get("path_prefix") and not match_path(
                    event.get("path", ""), scope["path_prefix"])):
            integrity_issue = True
            continue
        if event["ref"] in refs and refs[event["ref"]] != event:
            integrity_issue = True
            continue
        refs[event["ref"]] = event
    complete = bool(collection.get("complete") and collection.get("coverage_confirmed")
                    and collection.get("target_scope_confirmed") and not integrity_issue
                    and collection.get("stats", {}).get("invalid_events", 0) == 0
                    and collection.get("stats", {}).get("truncated", 0) == 0)
    stages = []
    ids = set()
    for stage in design["stages"]:
        if (not isinstance(stage, dict) or not isinstance(stage.get("id"), str)
                or not stage["id"] or stage["id"] in ids
                or any(not isinstance(stage.get(key, []), list) for key in (
                    "required_fields", "event_kinds", "path_contains", "evidence_refs", "depends_on"))):
            raise ValueError("hunt stage is invalid")
        ids.add(stage["id"])
        required = stage.get("required_fields", [])
        kinds = stage.get("event_kinds", [])
        paths = stage.get("path_contains", [])
        cited = stage.get("evidence_refs", [])
        if (len(required) > 16 or len(cited) > 10 or len(kinds) > 16 or len(paths) > 16
                or any(not isinstance(value, str) or not value for value in
                       [*required, *kinds, *paths, *cited, *stage.get("depends_on", [])])):
            raise ValueError("hunt stage exceeds limits")
        valid = []
        known = []
        missing = set()
        rejected = 0
        for ref in cited:
            event = refs.get(ref)
            if event is None:
                rejected += 1
                continue
            if event.get("known_artex"):
                known.append(ref)
                continue
            if (kinds and event.get("event_kind", "").lower() not in
                    {kind.lower() for kind in kinds}) or (paths and not any(
                        path in event.get("path", "") for path in paths)):
                rejected += 1
                continue
            missing.update(field for field in required if not _present(event, field))
            valid.append(ref)
        candidates = [event for event in refs.values() if not event.get("known_artex")
                      and (not kinds or event.get("event_kind", "").lower() in
                           {kind.lower() for kind in kinds})
                      and (not paths or any(path in event.get("path", "") for path in paths))]
        for field in required:
            if not any(_present(event, field) for event in candidates):
                missing.add(field)
        if rejected or integrity_issue or missing:
            status = "insufficient_data"
        elif valid:
            status = "evidence_observed"
        elif complete and not candidates and (kinds or paths):
            status = "not_observed"
        else:
            status = "insufficient_data"
        stages.append({"stage_id": stage["id"], "status": status,
                       "evidence_refs": valid, "known_verification_refs": known,
                       "missing_fields": sorted(missing), "rejected_observations": rejected,
                       "depends_on": stage.get("depends_on", [])})
    statuses = {stage["stage_id"]: stage["status"] for stage in stages}
    for stage in stages:
        dependencies = stage.pop("depends_on")
        stage["dependencies_observed"] = all(
            statuses.get(item) == "evidence_observed" for item in dependencies
        )
        if not stage["dependencies_observed"] and dependencies:
            stage["status"] = "insufficient_data"
    return {"status": "completed" if all(item["status"] != "insufficient_data"
                                           for item in stages) else "insufficient_data",
            "scope_coverage_confirmed": complete, "stages": stages,
            "warnings": ["impact_not_proven", *(["collection_integrity_gap"] if integrity_issue else [])]}
