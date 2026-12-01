"""Close a finished Run's Gateway evidence: finalize the session, seal it, verify the Run against it, and say exactly what happened.

Who calls what: the Run's lifecycle owner (``LocalOrchestrator._finish``) hands this module three callables for the parts that
belong to the Gateway side, so the policy here does not depend on how the Gateway is reached:

* ``finalize()``  ends the observer session (Gateway Controller finalize);
* ``seal(destination)``  writes the sealed export into the Run archive and returns the manifest;
* ``verify(agent_run_dir, export_dir)``  re-verifies the same Run's findings against that export (the Agent's post-run step).

Policy by how the Run ended (``POLICY``): every ending seals and verifies what the Gateway recorded, because what happened before a
failure or a stop is still evidence. Only the claim differs: a Run that did not run to its own end is ``partial``. Nothing here ever
says a goal was reached, and a failed stage is never replaced by weaker evidence: the verification state stays exactly as far as it got.

Idempotent: a closed Run is not sealed or verified again (a sealed export is never rewritten), a half-done closure resumes at the
stage that failed, and two concurrent closers cannot both write.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

CLOSURE_FILE = "gateway-closure.json"
LOCK_FILE = "gateway-closure.lock"
LOCK_STALE_SECONDS = 120

# How the Run ended -> what is promised about the evidence.
POLICY: dict[str, dict[str, Any]] = {
    "completed": {"scope": "complete_to_end", "seal": True, "verify": True},
    "step_limit": {"scope": "complete_to_end", "seal": True, "verify": True},
    "waiting": {"scope": "complete_to_end", "seal": True, "verify": True},
    "failed": {"scope": "partial_run_ended_early", "seal": True, "verify": True},
    "timeout": {"scope": "partial_run_ended_early", "seal": True, "verify": True},
    "stopped": {"scope": "partial_run_ended_early", "seal": True, "verify": True},
}


def ending(status: str | None, termination_reason: str | None = None) -> str:
    """The policy key for a Run's final status (and, for a completed one, how it stopped)."""
    if status == "completed" and termination_reason in ("step_limit", "waiting"):
        return termination_reason
    if status in ("stopped", "cancelled", "canceled"):
        return "stopped"
    if status == "failed" and termination_reason == "timeout":
        return "timeout"
    return status if status in POLICY else "failed"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seal_module(gateway_dir: Path | None = None):
    """seal.py loaded by path: it needs only the standard library, not the Gateway's web dependencies."""
    candidates = [Path(__file__).resolve().parents[3] / "gateway" / "observer" / "tempera_gateway" / "seal.py"]
    if gateway_dir is not None:
        candidates.insert(0, Path(gateway_dir) / "tempera_gateway" / "seal.py")
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("tempera_gateway_seal_closure", path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            return module
    raise FileNotFoundError("gateway seal module is not available")


def export_integrity(export_dir: Path, source_dir: Path | None = None) -> dict[str, Any]:
    """Whether a sealed export is still what the Gateway sealed.

    The manifest's own hashes catch an edit to the export. When the Gateway's original evidence is given (it lives in the Gateway's
    own trust domain, read-only here) the export is also rebuilt from it and compared byte for byte, which catches an edit that
    updated the manifest to match.
    """
    try:
        manifest = json.loads((export_dir / "manifest.json").read_text(encoding="utf-8"))
        entry = next(f for f in manifest["files"] if f["path"] == "events.jsonl")
        events = export_dir / "events.jsonl"
        if _sha256(events) != entry["sha256"] or events.stat().st_size != entry["bytes"]:
            return {"status": "manifest_mismatch", "detail": "events.jsonl no longer matches its manifest entry"}
    except (OSError, ValueError, KeyError, StopIteration, TypeError):
        return {"status": "manifest_unreadable", "detail": "manifest.json or events.jsonl is missing or malformed"}
    if source_dir is None:
        return {"status": "ok", "checked_against_source": False}
    try:
        source = Path(source_dir) / "events.jsonl"
        if _sha256(source) != manifest.get("source_events_sha256"):
            return {"status": "source_mismatch", "detail": "the Gateway's original events differ from the sealed copy's source hash"}
        module = _seal_module()
        native = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
        rebuilt = "".join(json.dumps(module._flatten(item), ensure_ascii=False, sort_keys=True) + chr(10)
                          for item in sorted(native, key=lambda item: int(item.get("seq", 0)))).encode("utf-8")
        if rebuilt != events.read_bytes():
            return {"status": "export_rebuild_mismatch", "detail": "the export is not what the original evidence produces"}
    except (OSError, ValueError, FileNotFoundError):
        return {"status": "source_unavailable", "detail": "the Gateway's original evidence could not be read for comparison"}
    return {"status": "ok", "checked_against_source": True}


def _load(root: Path) -> dict[str, Any]:
    try:
        value = json.loads((root / CLOSURE_FILE).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _store(root: Path, value: dict[str, Any]) -> None:
    temporary = root / (CLOSURE_FILE + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + chr(10), encoding="utf-8")
    os.replace(temporary, root / CLOSURE_FILE)


class _Lock:
    def __init__(self, root: Path) -> None:
        self.path = root / LOCK_FILE
        self.held = False

    def __enter__(self) -> "_Lock":
        try:
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            self.held = True
        except FileExistsError:
            try:
                if time.time() - self.path.stat().st_mtime > LOCK_STALE_SECONDS:
                    self.path.unlink()
                    return self.__enter__()
            except OSError:
                pass
        return self

    def __exit__(self, *exc: object) -> None:
        if self.held:
            self.path.unlink(missing_ok=True)


def _agent_run_dir(root: Path) -> Path | None:
    runs = root / "agent" / "runs"
    found = sorted(path for path in runs.iterdir() if path.is_dir()) if runs.is_dir() else []
    return found[0] if len(found) == 1 else None


def verify_with_subprocess(agent_run_dir: Path, export_dir: Path) -> dict[str, Any]:
    """The Agent's post-run step, run the way the Agent itself is launched (same interpreter and PYTHONPATH)."""
    env = os.environ.copy()
    env["PYTHONPATH"] = "/opt/tempera/packages/tempera-agent/src" + os.pathsep + env.get("PYTHONPATH", "")
    result = subprocess.run([sys.executable, "-m", "tempera.verification.post_run", str(agent_run_dir), str(export_dir)],
                            capture_output=True, text=True, timeout=120, env=env)
    if result.returncode != 0:
        raise RuntimeError("post-run verification refused or failed")
    return json.loads(result.stdout.strip().splitlines()[-1])


def close_run_evidence(root: Path, run_id: str, status: str | None, *,
                       finalize: Callable[[], Any], seal: Callable[[Path], dict[str, Any]],
                       verify: Callable[[Path, Path], dict[str, Any]] = verify_with_subprocess,
                       termination_reason: str | None = None, source_dir: Path | None = None) -> dict[str, Any]:
    """Run the closure for one Run and return (and store) its exact state. Safe to call again."""
    root = Path(root)
    key = ending(status, termination_reason)
    policy = POLICY[key]
    with _Lock(root) as lock:
        if not lock.held:
            return {**_load(root), "in_progress": True}
        state = _load(root)
        state.update({"run_id": run_id, "ending": key, "evidence_scope": policy["scope"]})
        state["attempts"] = int(state.get("attempts", 0)) + 1
        export = root / "gateway-export"

        # 1. session and seal
        sealed = state.get("seal", {}).get("status") in ("sealed", "already_sealed") and (export / "manifest.json").is_file()
        if sealed:
            state["seal"] = {**state["seal"], "status": "already_sealed"}
        else:
            state["session"], state["seal"] = {"status": "not_finalized"}, {"status": "not_sealed"}
            try:
                finalize()
                state["session"] = {"status": "finalized", "at": _now()}
            except Exception as exc:  # noqa: BLE001 - recorded by class only; the seal below refuses an unclean session
                state["session"] = {"status": "finalize_failed", "error": type(exc).__name__}
            try:
                manifest = seal(export)
                state["seal"] = {"status": "sealed", "at": _now(), "event_count": manifest.get("event_count"),
                                 "manifest_run_id": manifest.get("run_id"),
                                 "manifest_sha256": _sha256(export / "manifest.json")}
                sealed = True
            except Exception as exc:  # noqa: BLE001
                state["seal"] = {"status": "failed", "error": type(exc).__name__}

        # 2. integrity of what was sealed (and, when the original evidence is reachable, against it)
        if sealed:
            state["integrity"] = export_integrity(export, source_dir)
        else:
            state["integrity"] = {"status": "not_applicable"}

        # 3. verification of this Run against it
        verification = state.get("verification", {})
        if verification.get("status") == "verified_against_gateway" and state["integrity"]["status"] != "ok":
            # The export changed after it was verified against: that verdict no longer stands.
            state["verification"] = {**verification, "status": "invalidated",
                                     "reason": "export_integrity_" + state["integrity"]["status"]}
        elif verification.get("status") == "verified_against_gateway":
            pass  # already done; a stored verdict is not recomputed
        elif not policy["verify"]:
            state["verification"] = {"status": "not_attempted", "reason": "policy"}
        elif not sealed:
            state["verification"] = {"status": "not_attempted", "reason": "seal_failed"}
        elif state["integrity"]["status"] != "ok":
            state["verification"] = {"status": "not_attempted", "reason": "export_integrity_" + state["integrity"]["status"]}
        else:
            agent_dir = _agent_run_dir(root)
            if agent_dir is None:
                state["verification"] = {"status": "not_attempted", "reason": "agent_run_not_found"}
            elif agent_dir.name != run_id:
                # The verifier only trusts a manifest for the Agent's own run id; say so instead of weakening that.
                state["verification"] = {"status": "not_attempted", "reason": "run_id_mismatch",
                                         "agent_run_id": agent_dir.name, "gateway_run_id": run_id}
            elif not (agent_dir / "verification-shadow.json").is_file():
                state["verification"] = {"status": "not_attempted", "reason": "no_shadow_results"}
            else:
                try:
                    summary = verify(agent_dir, export)
                    state["verification"] = {"status": "verified_against_gateway", "at": _now(),
                                             "manifest_verified": summary.get("manifest_verified"),
                                             "metrics": summary.get("metrics")}
                except Exception as exc:  # noqa: BLE001
                    state["verification"] = {"status": "failed", "error": type(exc).__name__}
        state["updated_at"] = _now()
        _store(root, state)
        return state


def read(root: Path) -> dict[str, Any] | None:
    """The stored closure state of a Run archive, for display."""
    value = _load(Path(root))
    return value or None
