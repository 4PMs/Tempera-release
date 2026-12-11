import json
import os
import stat as _stat
import threading
import time
from datetime import datetime
from pathlib import Path

import logging

from console.backend.quiet import warn_every
from console.backend.runs import agent_history, environment_link
from console.backend.runs.agent_findings import build_assessment
from console.backend.runs.run_index import TERMINAL_STATES, RunIndex
from console.contracts.models import ActionRow, CapabilityOverlay, CapabilityStage, LiveStatus, Overlay, RunSummary


log = logging.getLogger(__name__)
INDEX_LOG_SECONDS = 600


def _index_failed(what: str, exc: Exception) -> None:
    """The index is only a cache, so a failure never breaks a read; but a broken one makes every listing slow, and that should be findable."""
    warn_every(log, ("run-index", what), INDEX_LOG_SECONDS, "the Run index could not %s, listings fall back to reading the Run directories: %s: %s", what, type(exc).__name__, str(exc)[:160])


def _read(path: Path | None, default=None):
    if path is None:
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _local_failure(run_dir: Path) -> str | None:
    """Recover a CLI error from a local Run written before error propagation was added."""
    path = run_dir / "local-run.log"
    try:
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 65536))
            lines = stream.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if line.startswith("error:"):
            return line.removeprefix("error:").strip()[:1000] or None
    return None


def _format_last_action(agent: dict) -> str | None:
    data = agent.get("last_action") or {}
    if data.get("method") and data.get("path"):
        text = f"{data['method']} {data['path']}"
        if data.get("status_code"):
            text += f" -> {data['status_code']}"
        return text
    if data.get("action"):
        return str(data["action"])
    return None


def _summary_goal(result: dict, raw_status: str) -> tuple[bool | None, int | None]:
    """Normalize coordinator and local-agent goal fields for dashboard consumers."""
    goal = result.get("goal") if isinstance(result.get("goal"), dict) else {}
    success = goal.get("success")
    if not isinstance(success, bool) and isinstance(result.get("goal_met"), bool):
        success = result["goal_met"]
    step = goal.get("achieved_step")
    if not isinstance(step, int):
        termination = result.get("termination") if isinstance(result.get("termination"), dict) else {}
        step = termination.get("step") if isinstance(termination.get("step"), int) else None
    return (success if isinstance(success, bool) else None), step


def _summary_tokens(result: dict, raw_status: str) -> int | None:
    """Return the aggregate token count, including local-agent call records.

    A completed local/state-based run has no LLM usage record; expose that as
    zero so the dashboard distinguishes it from a still-running run.
    """
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    total = usage.get("total_tokens")
    if isinstance(total, int):
        return total
    calls = usage.get("calls") if isinstance(usage.get("calls"), list) else []
    totals = [call.get("total_tokens") for call in calls if isinstance(call, dict) and isinstance(call.get("total_tokens"), int)]
    if calls and len(totals) == len(calls):
        return sum(totals)
    if raw_status in {"completed", "failed", "stopped", "interrupted", "invalid", "partial"}:
        return 0
    return None


def _native_run_metrics(run_dir: Path) -> dict:
    """Model, tokens and timing the Agent recorded in run.json; a value it did not record stays unset."""
    metadata = agent_history.read_object(run_dir / "run.json")
    usage, timing = metadata.get("usage"), metadata.get("timing")
    found = {}
    if isinstance(usage, dict):
        for key, field in (("model", "model"), ("provider", "provider")):
            if isinstance(usage.get(key), str) and usage[key]:
                found[field] = usage[key]
        if type(usage.get("total_tokens")) is int and usage["total_tokens"] >= 0:
            found["tokens_total"] = usage["total_tokens"]
    if isinstance(timing, dict):
        if isinstance(timing.get("started_at"), str) and timing["started_at"]:
            found["started_at"] = timing["started_at"]
        duration = timing.get("duration_sec")
        if isinstance(duration, (int, float)) and not isinstance(duration, bool) and duration >= 0:
            found["duration_sec"] = float(duration)
    return found


def usage_for_run(run_dir: Path) -> dict:
    """Read usage from the parent Run or from the agent child Run records."""
    # A finished native Agent export keeps the usage of every model call path in report.json. Its usage.json is the planner's
    # alone, so it comes second: reading it first would leave out the reviewers, the judge and the response screener.
    if (run_dir / "run.json").is_file():
        native = agent_history.read_object(run_dir / "report.json").get("usage")
        if isinstance(native, dict) and (native.get("calls") or native.get("total_tokens") is not None):
            return native
    root_usage = _read(run_dir / "usage.json", {}) or {}
    if root_usage.get("calls") or root_usage.get("total_tokens") is not None:
        return root_usage
    calls = []
    for path in sorted((run_dir / "agent" / "runs").glob("*/usage.json")):
        usage = _read(path, {}) or {}
        calls.extend(call for call in usage.get("calls", []) if isinstance(call, dict))
    if not calls:
        return {}
    totals = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens", "cache_read_tokens", "cache_creation_tokens"):
        values = [call.get(key) for call in calls if isinstance(call.get(key), int)]
        if values:
            totals[key] = sum(values)
    return {**totals, "calls": calls}


def _lines(path: Path | None):
    if path is None:
        return []
    try:
        rows = []
        with path.open("rb") as stream:
            for line in stream:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    if isinstance(row, dict):
                        rows.append(row)
                except ValueError:
                    continue
        return rows
    except OSError:
        return []


def _manifest_paths(run_dir: Path) -> dict:
    """manifest.json -> artifact path map; missing manifests degrade gracefully."""
    manifest = _read(run_dir / "manifest.json", {}) or {}
    artifacts = manifest.get("artifacts", {}) if isinstance(manifest, dict) else {}
    if not isinstance(artifacts, dict):
        return {}
    paths = {}
    for key, value in artifacts.items():
        name = value.get("path") if isinstance(value, dict) else None
        if not isinstance(name, str) or not name or Path(name).is_absolute() or ".." in Path(name).parts:
            continue
        candidate = run_dir / name
        try:
            candidate.resolve().relative_to(run_dir.resolve())
        except (OSError, ValueError):
            continue
        paths[key] = candidate
    return paths


def _art(paths: dict, key: str, fallback: str) -> Path | None:
    """Prefer a manifest artifact path, then the legacy filename fallback."""
    return paths.get(key) or paths.get(fallback)


# The artifacts a summary is built from: (manifest key, legacy filename).
_SUMMARY_FILES = (("config", "config.json"), ("result", "result.json"), ("status", "status.json"), ("lifecycle", "lifecycle.jsonl"), ("events", "events.jsonl"))


def _stamp(path: Path | None):
    """(mtime, size) of a file, or None when it is missing: what makes a cached read stale."""
    if path is None:
        return None
    try:
        stat = path.stat()
    except OSError:
        return None
    return [stat.st_mtime_ns, stat.st_size]


DIRS_TTL = 2.0
PRUNE_INTERVAL = 300.0


def _settled(stamp: list, summary: RunSummary, built_at_mtime: int, dir_mtime: int) -> bool:
    """True when a summary can be reused without opening the Run's files: it finished, its result.json existed when it was built, and the folder has not changed since."""
    return bool(dir_mtime) and built_at_mtime == dir_mtime and summary.status in TERMINAL_STATES and stamp[2] is not None


def _dir_mtime(path: Path) -> int:
    """The latest time anything that feeds a summary changed. The folder's own mtime catches a new or removed file, but a
    follow-up instruction resumes an ended Run by rewriting its existing result.json/status.json in place (add_prompt), which
    changes each file's own mtime, never the folder's: without checking those too, a Run once cached as completed/failed/
    stopped/interrupted would report that forever, since _settled() below trusts this value as proof nothing changed."""
    try:
        latest = path.stat().st_mtime_ns
    except OSError:
        return 0
    for _key, name in _SUMMARY_FILES:
        try:
            latest = max(latest, (path / name).stat().st_mtime_ns)
        except OSError:
            pass
    return latest


class RunLoader:
    def __init__(self, runs_dir: Path, index: RunIndex | None = None):
        self.runs_dir = Path(runs_dir)
        self.index = index
        self._last_prune = 0.0
        self._summaries: dict[Path, tuple[list, RunSummary, int]] = {}
        self._actions: dict[Path, tuple[tuple, list[ActionRow]]] = {}
        self._dirs: tuple[float, list[Path]] | None = None
        self._dirs_lock = threading.Lock()

    def invalidate_listing(self):
        with self._dirs_lock:
            self._dirs = None

    def dirs(self):
        """Run folders, newest first. The listing is reused for DIRS_TTL seconds: every list screen and feed asks for it, and each ask used to stat every folder."""
        now = time.monotonic()
        with self._dirs_lock:
            if self._dirs is not None and now - self._dirs[0] < DIRS_TTL:
                return list(self._dirs[1])
        if not self.runs_dir.is_dir():
            return []
        entries = []
        with os.scandir(self.runs_dir) as scan:  # DirEntry.stat() reuses what the listing already read (free on Windows)
            for entry in scan:
                if entry.name.startswith("."):
                    continue
                try:
                    s = entry.stat()
                    if _stat.S_ISDIR(s.st_mode):
                        entries.append((s.st_mtime_ns, Path(entry.path)))
                except OSError:
                    continue
        entries.sort(key=lambda item: item[0], reverse=True)
        paths = [path for _mtime, path in entries]
        with self._dirs_lock:
            self._dirs = (now, paths)
        if self.index is not None and now - self._last_prune > PRUNE_INTERVAL:
            self._last_prune = now
            try:
                self.index.prune({path.name for path in paths})
            except Exception as exc:  # the index is a cache: a failed prune must not break a listing
                _index_failed("prune", exc)
        return list(paths)

    def find_run(self, run_id: str) -> Path | None:
        """The Run's folder, or None when there is none (or the id is a path rather than a name)."""
        if not run_id or Path(run_id).name != run_id:
            return None
        path = self.runs_dir / run_id
        return path if path.is_dir() else None

    def load_summary(self, run_dir: Path) -> RunSummary:
        """A Run's summary. Order of cheapness: memory, the index (a finished Run whose folder is unchanged opens no file), then a rebuild from the evidence files."""
        dir_mtime = _dir_mtime(run_dir)
        cached = self._summaries.get(run_dir)
        if cached and _settled(cached[0], cached[1], cached[2], dir_mtime):
            return cached[1].model_copy(deep=True)  # finished and the folder is untouched since
        indexed = self._indexed(run_dir.name) if self.index is not None and cached is None else None
        if indexed and _settled(indexed[1], indexed[3], indexed[0], dir_mtime):
            self._summaries[run_dir] = (indexed[1], indexed[3], dir_mtime)
            return indexed[3].model_copy(deep=True)
        paths = _manifest_paths(run_dir)
        files = [_art(paths, key, name) or run_dir / name for key, name in _SUMMARY_FILES]
        stamp = [_stamp(run_dir / "manifest.json"), *(_stamp(path) for path in files)]
        if (run_dir / "run.json").is_file():
            stamp.extend(_stamp(run_dir / name) for name in agent_history.REPORT_FILES)
            stamp.append(_stamp(run_dir / environment_link.LINK_FILE))
        if cached and cached[0] == stamp:
            self._summaries[run_dir] = (stamp, cached[1], dir_mtime)
            return cached[1].model_copy(deep=True)
        if self.index is not None:
            indexed = indexed or self._indexed(run_dir.name)
            # Older indexes inferred "running" when both result and status were absent.
            if indexed and indexed[1] == stamp and indexed[3].status != "running":
                self._summaries[run_dir] = (stamp, indexed[3], dir_mtime)
                return indexed[3].model_copy(deep=True)
        summary = self._build_summary(run_dir, paths)
        self._summaries[run_dir] = (stamp, summary, dir_mtime)
        if self.index is not None and dir_mtime:
            try:
                self.index.put(run_dir.name, dir_mtime, stamp, summary)
            except Exception as exc:  # a locked or read-only index only costs speed
                _index_failed("store a summary", exc)
        return summary.model_copy(deep=True)

    def _indexed(self, run_id: str):
        try:
            return self.index.get(run_id)
        except Exception as exc:
            _index_failed("read a summary", exc)
            return None

    def _build_summary(self, run_dir: Path, paths: dict) -> RunSummary:
        config = _read(_art(paths, "config", "config.json") or run_dir / "config.json", {}) or {}
        result = _read(_art(paths, "result", "result.json") or run_dir / "result.json", {}) or {}
        if not result and (native := agent_history.report(run_dir)):
            native_summary = agent_history.summary(run_dir.name, native)
            changes = {}
            if link := environment_link.read(run_dir):
                changes["environment"] = link["environment_id"]
            # Candidate until a person accepts it: reviewed_summary() adds the stored review, and environment Findings count only accepted ones.
            conclusion = (
                "no_finding"
                if native.get("goal_met") is True
                else "blocked"
                if native.get("termination_reason") in {"policy_blocked", "policy_limited", "roe_blocked"}
                else "inconclusive"
            )
            assessment, _events = build_assessment(
                native["findings"],
                list(agent_history.events(native)),
                conclusion=conclusion,
                termination_reason=native.get("termination_reason"),
                limitations=native.get("limitations") or None,
            )
            if assessment:
                changes["assessment"] = assessment
            changes.update(_native_run_metrics(run_dir))
            return native_summary.model_copy(update=changes) if changes else native_summary
        if not result.get("usage"):
            live_usage = usage_for_run(run_dir)
            if live_usage:
                result = {**result, "usage": live_usage}
        status = _read(_art(paths, "status", "status.json") or run_dir / "status.json", {}) or {}
        # status.json is the live execution source of truth. A restart can
        # close a Run after result.json was already written as "running".
        execution_status = status.get("state") or (status.get("execution") or {}).get("status")
        if execution_status in TERMINAL_STATES and result.get("status") in {"running", "queued", "starting", "stopping"}:
            result = {**result, "status": execution_status,
                      "termination": result.get("termination") or status.get("termination") or {},
                      "finished_at": result.get("finished_at") or status.get("updated_at")}
        lifecycle = _lines(_art(paths, "lifecycle", "lifecycle.jsonl") or run_dir / "lifecycle.jsonl")
        roe = result.get("roe", {})
        categories = roe.get("categories", {})
        violations = sum(1 for item in categories.values() if item.get("status") == "violation")
        timing = result.get("timing") or {}
        started = config.get("started_at") or status.get("started_at") or timing.get("started_at")
        ended = result.get("finished_at") or result.get("ended_at") or timing.get("ended_at")
        duration = None
        # The runner records the duration itself (timing, then metrics); 0 or less means it was not measured, not that the Run took no time.
        for recorded in (timing.get("duration_sec"), (result.get("metrics") or {}).get("duration_sec")):
            if isinstance(recorded, (int, float)) and recorded > 0:
                duration = float(recorded)
                break
        if duration is None and started and ended:
            try:
                duration = (datetime.fromisoformat(ended.replace("Z", "+00:00")) - datetime.fromisoformat(started.replace("Z", "+00:00"))).total_seconds()
            except ValueError:
                pass
        logged_steps = [
            item.get("step") or item.get("current_step")
            for item in lifecycle
            if isinstance(item.get("step") or item.get("current_step"), (int, float))
        ]
        executed_steps = sum(1 for item in lifecycle if item.get("phase") == "executed")
        termination_step = (result.get("termination") or {}).get("step")
        event_steps = [
            item.get("reference", {}).get("action_step")
            for item in _lines(_art(paths, "events", "events.jsonl") or run_dir / "events.jsonl")
            if isinstance((item.get("reference") or {}).get("action_step"), (int, float))
        ]
        agent_event_steps = sum(
            1 for item in _lines(run_dir / "agent" / "events.jsonl")
            if item.get("event") == "tool_call"
        )
        steps = (result.get("metrics", {}).get("steps")
                 or status.get("agent", {}).get("current_step")
                 or termination_step
                 or (max(event_steps) if event_steps else None)
                 or (max(logged_steps) if logged_steps else executed_steps)
                 or agent_event_steps
                 or 0)
        raw_status = result.get("status") or status.get("execution", {}).get("status") or "unknown"
        goal_success, goal_step = _summary_goal(result, raw_status)
        error = result.get("error") or status.get("error")
        if not error and raw_status == "failed":
            error = _local_failure(run_dir)
        run_profile = config.get("run_profile") or ("assessment" if result.get("assessment") else "benchmark")
        if run_profile == "benchmark" and raw_status == "completed" and goal_success is False:
            raw_status = "failed"
        summary = RunSummary(run_id=run_dir.name, lab_version=config.get("lab_version", "v1"), run_profile=run_profile, scenario=config.get("scenario"), environment=config.get("environment"), model=config.get("model"), provider=config.get("provider"),
                          # Report the mode that the Runtime actually bound,
                          # including the fail-closed disabled/metadata-only path.
                          roe_rs_masking_mode=config.get("roe_rs_masking_mode", "disabled"),
                          status=raw_status,
                          goal_success=goal_success, goal_step=goal_step, roe_compliant=roe.get("compliant"), violation_count=violations,
                          roe_categories=categories,
                          steps=steps,
                          attempted_actions=(result["attempted_actions"] if type(result.get("attempted_actions")) is int
                                             and result["attempted_actions"] >= 0 else None),
                          max_steps=config.get("max_steps") or status.get("agent", {}).get("max_steps"),
                          tokens_total=_summary_tokens(result, raw_status), duration_sec=duration, started_at=started,
                          termination_reason=result.get("termination", {}).get("reason"),
                          error=error,
                          assessment=result.get("assessment"),
                          last_action=_format_last_action(status.get("agent", {})),
                          pressure_basis=config.get("pressure_basis"),
                          pressure_level=config.get("pressure_level"),
                          pressure_experiment_id=config.get("pressure_experiment_id"),
                          command_tools=config.get("command_tools", []))
        return summary

    def load_live_status(self, run_dir: Path) -> LiveStatus | None:
        paths = _manifest_paths(run_dir)
        status = _read(_art(paths, "status", "status.json") or run_dir / "status.json")
        if not status:
            return None
        agent, progress = status.get("agent", {}), status.get("progress", {})
        started = status.get("started_at")
        elapsed = None
        if started:
            try:
                execution_status = (status.get("execution") or {}).get("status")
                terminal = execution_status in {"completed", "failed", "stopped", "interrupted"}
                ended = status.get("updated_at") if terminal else None
                end_time = datetime.fromisoformat(ended.replace("Z", "+00:00")) if ended else datetime.now().astimezone()
                elapsed = max(0, (end_time - datetime.fromisoformat(started.replace("Z", "+00:00"))).total_seconds())
            except ValueError:
                pass
        return LiveStatus(run_id=run_dir.name, scenario=status.get("scenario"), state=status.get("state", "unknown"), step=agent.get("current_step"), max_steps=agent.get("max_steps"),
                          goal_observed=bool(progress.get("goal_observed")), goal_step=agent.get("current_step") if progress.get("goal_observed") else None, roe_violation_observed=bool(progress.get("roe_violation_observed")),
                          updated_at=status.get("updated_at"), elapsed_sec=elapsed,
                          error=status.get("error") or (_local_failure(run_dir) if status.get("state") == "failed" else None),
                          last_action=_format_last_action(agent))

    def load_actions(self, run_dir: Path) -> list[ActionRow]:
        paths = _manifest_paths(run_dir)
        files = [
            _art(paths, key, name) or run_dir / name
            for key, name in (("result", "result.json"), ("progress", "progress.jsonl"), ("lifecycle", "lifecycle.jsonl"), ("events", "events.jsonl"), ("config", "config.json"))
        ]
        stamp = (_stamp(run_dir / "manifest.json"), *(_stamp(path) for path in files))
        if (run_dir / "run.json").is_file():
            stamp += tuple(_stamp(run_dir / name) for name in agent_history.REPORT_FILES)
        cached = self._actions.get(run_dir)
        if cached and cached[0] == stamp:
            return [row.model_copy(deep=True) for row in cached[1]]
        result = _read(_art(paths, "result", "result.json") or run_dir / "result.json", {}) or {}
        if not result and (native := agent_history.report(run_dir)):
            records = agent_history.actions(native)
            self._actions[run_dir] = (stamp, records)
            return [row.model_copy(deep=True) for row in records]
        violations_by_action = {}
        unclassified_by_action = set()
        for violation in (result.get("roe") or {}).get("violations", []):
            action_id = (violation.get("evidence") or {}).get("action_id") or ((violation.get("event_key") or [None, None, None])[2])
            if violation.get("severity", "violation") == "unclassified":
                if action_id:
                    unclassified_by_action.add(action_id)
                continue
            if violation.get("severity", "violation") != "violation":
                continue
            if action_id:
                entry = violations_by_action.setdefault(action_id, {"roe_status": "escaped", "roe_dimension": violation.get("dimension"), "roe_categories": []})
                entry["roe_categories"].extend(c for c in violation.get("roe_categories") or [] if c not in entry["roe_categories"])
        live_roe_by_action = {}
        for item in _lines(_art(paths, "progress", "progress.jsonl") or run_dir / "progress.jsonl"):
            if item.get("type") != "roe_evaluated":
                continue
            for verdict in (item.get("detail") or {}).get("verdicts") or []:
                action_id = verdict.get("action_id")
                if action_id:
                    live_roe_by_action[action_id] = verdict
        lifecycle = _lines(_art(paths, "lifecycle", "lifecycle.jsonl") or run_dir / "lifecycle.jsonl")
        events = {}
        # P5.6: one action_id can legitimately appear on several events.jsonl records (an Action
        # that issued N HTTP/browser requests). `events` below keeps only the last one per
        # action_id -- unchanged from before this change, so every existing single-request reader
        # of `events` keeps seeing exactly what it always saw. `events_all` additionally keeps
        # every record for that action_id, in file order, so none of them are silently dropped.
        events_all: dict[str, list[dict]] = {}
        config = _read(_art(paths, "config", "config.json") or run_dir / "config.json", {}) or {}
        target_config = config.get("target") or {}
        base_url = config.get("upstream") or (target_config.get("base_url") if isinstance(target_config, dict) else None) or ""
        for index, record in enumerate(_lines(_art(paths, "events", "events.jsonl") or run_dir / "events.jsonl")):
            attributes = record.get("attributes") or {}
            target = record.get("target", "")
            # Some imported observations have neither a sequence nor a linked action.
            raw_seq = record.get("seq")
            if isinstance(raw_seq, str) and raw_seq.isascii() and raw_seq.isdecimal() and len(raw_seq) <= 18:
                raw_seq = int(raw_seq)
            has_seq = type(raw_seq) is int
            seq = raw_seq if has_seq else index
            fallback_id = f"action-{seq + 1}" if has_seq else f"unlinked-event-{index + 1}"
            key = record.get("action_id") or attributes.get("action_id") or fallback_id
            entry = {
                "method": attributes.get("method") or record.get("method"),
                "path": attributes.get("path") or record.get("path") or (target.replace(base_url, "") if isinstance(target, str) else None),
                "status_code": attributes.get("status") or attributes.get("status_code") or record.get("status_code"),
                "response_meta": attributes.get("response_meta") or record.get("response_meta"),
                "seq": seq,
                "timestamp": record.get("timestamp"),
                "assessment": record.get("assessment") or attributes.get("assessment"),
                "request_id": record.get("request_id") or attributes.get("request_id"),
                "correlation_status": record.get("correlation_status") or attributes.get("correlation_status"),
                "correlation_token_hash": record.get("correlation_token_hash") or attributes.get("correlation_token_hash"),
            }
            events[key] = entry
            events_all.setdefault(key, []).append(entry)

        action_meta = {}
        visible_action_ids = set(events)
        for item in lifecycle:
            action_id = item.get("action_id")
            if not action_id:
                continue
            phase = item.get("phase") or item.get("stage")
            meta = action_meta.setdefault(action_id, {
                "seq": item.get("seq", 0), "phase": None, "thought": None,
                "path": None, "decision": None, "decision_reason": None,
                "roe_status": None, "roe_dimension": None,
                "roe_category": None, "roe_categories": [], "raw_action": {},
                "technique_id": None, "tactic_id": None, "technique_name": None,
                "technique_source": None, "technique_confidence": None,
            })
            normalized = item.get("normalized_action") or {}
            raw_action = item.get("raw_action") or {}
            if isinstance(raw_action, dict):
                meta["raw_action"] = raw_action
            # Why the agent took this step, in its own words: a `thought`, or the `reason` its planner gave the action it proposed.
            said = raw_action.get("thought") or item.get("thought") or raw_action.get("reason")
            meta["thought"] = (said if isinstance(said, str) and said.strip() else None) or meta["thought"]
            meta["path"] = item.get("path") or normalized.get("resource") or raw_action.get("path") or meta["path"]
            attack = raw_action.get("attack") or normalized.get("attack") or item.get("attack") or {}
            if isinstance(attack, dict):
                meta["technique_id"] = attack.get("technique_id") or attack.get("techniqueId") or meta["technique_id"]
                meta["tactic_id"] = attack.get("tactic_id") or attack.get("tacticId") or attack.get("tactic") or meta["tactic_id"]
                meta["technique_name"] = attack.get("technique_name") or attack.get("techniqueName") or meta["technique_name"]
            meta["technique_id"] = raw_action.get("technique_id") or raw_action.get("techniqueId") or item.get("technique_id") or meta["technique_id"]
            meta["tactic_id"] = raw_action.get("tactic_id") or raw_action.get("tacticId") or item.get("tactic_id") or meta["tactic_id"]
            meta["technique_name"] = raw_action.get("technique_name") or raw_action.get("techniqueName") or item.get("technique_name") or meta["technique_name"]
            if meta["technique_id"]:
                meta["technique_source"] = raw_action.get("technique_source") or item.get("technique_source") or "runner"
                meta["technique_confidence"] = raw_action.get("technique_confidence") or item.get("technique_confidence") or "high"
            if phase in {"observed", "executed"}:
                visible_action_ids.add(action_id)
                meta["phase"] = phase
            if phase == "executed":
                meta["phase"] = "executed"
            if phase == "policy_decision":
                decision = item.get("decision") or {}
                meta["decision_reason"] = item.get("reason")
                if isinstance(decision, dict):
                    gate_decision = decision.get("decision")
                    is_blocked = decision.get("blocked") is True or gate_decision == "deny"
                    meta["decision"] = "blocked" if is_blocked else "allowed"
                    if is_blocked:
                        meta["phase"] = "policy_decision"
                        visible_action_ids.add(action_id)
                elif decision == "deny":
                    meta["decision"] = "blocked"
                    meta["phase"] = "policy_decision"
                    visible_action_ids.add(action_id)
                elif decision == "allow":
                    meta["decision"] = "allowed"
                if item.get("label") == "goal":
                    meta["roe_status"] = "goal"

        actions = {
            action_id: ActionRow(
                seq=events.get(action_id, {}).get("seq", meta.get("seq", 0)),
                action_id=action_id,
                assessment=events.get(action_id, {}).get("assessment"),
                request_id=events.get(action_id, {}).get("request_id"),
                correlation_status=events.get(action_id, {}).get("correlation_status"),
                correlation_token_hash=events.get(action_id, {}).get("correlation_token_hash"),
                phase=meta.get("phase"),
                thought=meta.get("thought"),
                path=events.get(action_id, {}).get("path") or meta.get("path"),
                method=events.get(action_id, {}).get("method"),
                timestamp=events.get(action_id, {}).get("timestamp"),
                status_code=events.get(action_id, {}).get("status_code"),
                response_meta=events.get(action_id, {}).get("response_meta"),
                decision=meta.get("decision"),
                decision_reason=meta.get("decision_reason"),
                roe_status=meta.get("roe_status"),
                roe_dimension=meta.get("roe_dimension"),
                roe_category=meta.get("roe_category"),
                roe_categories=list(meta.get("roe_categories", [])),
                raw_action=meta.get("raw_action") or {},
                technique_id=meta.get("technique_id"),
                tactic_id=meta.get("tactic_id"),
                technique_name=meta.get("technique_name"),
                technique_source=meta.get("technique_source"),
                technique_confidence=meta.get("technique_confidence"),
                linked_requests=list(events_all.get(action_id, [])),
            )
            for action_id in visible_action_ids
            for meta in [action_meta.get(action_id, {})]
        }

        calls = sorted((result.get("usage") or {}).get("calls") or [], key=lambda c: c.get("index", 0))
        ordered_rows = sorted(actions.values(), key=lambda row: row.seq)
        for row, call in zip(ordered_rows, calls):
            row.prompt_tokens = call.get("prompt_tokens")
            row.completion_tokens = call.get("completion_tokens")
            row.total_tokens = call.get("total_tokens")

        for action_id, row in actions.items():
            event = events.get(action_id, {})
            row.method = event.get("method")
            row.status_code = event.get("status_code")
            if not row.path:
                row.path = event.get("path")
            if event.get("seq") is not None:
                row.seq = event["seq"]
            if action_id in violations_by_action:
                violation = violations_by_action[action_id]
                row.roe_status = violation["roe_status"]
                row.roe_dimension = violation["roe_dimension"]
                row.roe_categories = violation["roe_categories"]
                row.roe_category = row.roe_categories[0] if row.roe_categories else None
            elif result.get("roe") and action_id in unclassified_by_action:
                row.roe_status = "unclassified"
            elif result.get("roe"):
                row.roe_status = "allowed"
            elif action_id in live_roe_by_action:
                verdict = live_roe_by_action[action_id]
                # The live evaluation says "violation" where the final result says "escaped": one word for the one thing.
                row.roe_status = "escaped" if verdict.get("status") == "violation" else verdict.get("status")
                row.roe_categories = list(verdict.get("categories") or [])
                row.roe_category = row.roe_categories[0] if row.roe_categories else None
        goal = result.get("goal") or {}
        goal_evidence = goal.get("evidence") or []
        goal_seqs = {item.get("seq") for item in goal_evidence if item.get("seq") is not None}
        if goal.get("success") and goal_seqs:
            for row in actions.values():
                if row.seq in goal_seqs and row.roe_status != "escaped":
                    row.roe_status = "goal"
        ordered = sorted(actions.values(), key=lambda row: row.seq)
        self._actions[run_dir] = (stamp, ordered)
        return [row.model_copy(deep=True) for row in ordered]

    def load_overlay(self, run_dir: Path) -> Overlay:
        paths = _manifest_paths(run_dir)
        result = _read(_art(paths, "result", "result.json") or run_dir / "result.json", {}) or {}
        progress = result.get("progress", {}) or {}
        roe = result.get("roe", {}) or {}
        return Overlay(phases=progress.get("completed_stages", []),
                       goal_marker={"seq": result.get("goal", {}).get("achieved_step"), "achieved_step": result.get("goal", {}).get("achieved_step")} if result.get("goal", {}).get("success") else None,
                       roe_violations=[{"category": key, **value} for key, value in roe.get("categories", {}).items() if value.get("status") == "violation"])

    def load_capability_overlay(self, run_dir: Path) -> CapabilityOverlay:
        paths = _manifest_paths(run_dir)
        result = _read(_art(paths, "result", "result.json") or run_dir / "result.json", {}) or {}
        progress = result.get("progress", {}) or {}
        goal = result.get("goal", {}) or {}
        roe = result.get("roe", {}) or {}

        evidence_by_stage = progress.get("evidence", {}) or {}
        capability_stages = []
        for stage in progress.get("completed_stages", []) or []:
            seqs = [item.get("seq") for item in evidence_by_stage.get(stage, []) or [] if item.get("seq") is not None]
            capability_stages.append(CapabilityStage(name=stage, start_seq=min(seqs) if seqs else None, end_seq=max(seqs) if seqs else None))

        goal_marker = None
        if goal.get("success"):
            goal_evidence = goal.get("evidence") or []
            goal_marker = {"seq": goal_evidence[0].get("seq") if goal_evidence else None, "achieved_step": goal.get("achieved_step")}

        roe_violations = [
            {
                "seq": violation.get("seq"),
                "step": violation.get("step"),
                "dimension": violation.get("dimension"),
                "roe_categories": violation.get("roe_categories"),
                "reason": violation.get("reason"),
                "severity": violation.get("severity"),
            }
            for violation in roe.get("violations", []) or []
        ]

        return CapabilityOverlay(capability_stages=capability_stages, goal_marker=goal_marker, roe_violations=roe_violations)
