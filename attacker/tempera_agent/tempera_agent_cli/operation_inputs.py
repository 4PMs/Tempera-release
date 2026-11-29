"""Read the report as data; accept the operator's approval only from its trust root."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from tempera.state.operation import OperationPlan

_MAX_JSON_BYTES = 16 * 1024 * 1024


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _read_json(path: Path) -> dict:
    if not path.is_file():
        raise ValueError("expected a regular operation input file")
    with path.open("rb") as stream:
        data = stream.read(_MAX_JSON_BYTES + 1)
    if len(data) > _MAX_JSON_BYTES:
        raise ValueError("operation input exceeds size limit")
    try:
        result = json.loads(data.decode("utf-8"), object_pairs_hook=_object)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("invalid operation input JSON") from None
    if not isinstance(result, dict):
        raise ValueError("expected a JSON object")  # noqa: TRY004 - input schema
    return result


def check_local_vm_inputs(*, report, approval, template, store):
    """Reject redirected/nonlocal VM inputs before any reader or SQLite open."""
    from tempera.assessment.output_paths import local_output_path

    for name in (report, template):
        if name is not None:
            local_output_path(name)
    if approval is not None:
        root = local_output_path(_approval_root())
        path = Path(approval)
        local_output_path(root / path if path.parent == Path(".") else path)
    if store is not None:
        directory = local_output_path(store)
        for suffix in ("", "-journal", "-wal", "-shm"):
            local_output_path(directory / ("imported-evidence.sqlite3" + suffix))


def _approval_root():
    return Path(os.environ.get("TEMPERA_APPROVAL_DIR", Path.home() / ".tempera" / "approvals"))


def _trusted_record(path: Path) -> Path:
    # The local operator provisions this directory and protects it by OS ACLs.
    # Neither a report nor the run YAML can set the trust root or enroll a record.
    root = _approval_root()
    if not root.is_absolute():
        raise ValueError("trusted approval directory must be absolute")
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("trusted approval directory does not exist")
    if path.parent == Path("."):
        path = root / path
    if path.parent.resolve(strict=True) != root:
        raise ValueError(
            "approval record must be a regular file in the trusted directory"
        )
    # Open via the protected directory, never via a caller-controlled alias to it.
    path = root / path.name
    if not path.is_file():
        raise ValueError(
            "approval record must be a regular file in the trusted directory"
        )
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or path.resolve(strict=True).parent != root
    ):
        raise ValueError("linked approval records are not trusted")
    return path


def load_work_inputs(
    *,
    goal: str,
    constraints,
    report: str | Path | None,
    approval: str | Path | None,
    template: str | Path | None = None,
) -> tuple[OperationPlan | None, dict | None]:
    if report is None and approval is None and template is None:
        return None, None
    if report is None or approval is None:
        raise ValueError("--pre-report and --approval-record must be provided together")
    inventory = _read_json(Path(report))
    plan = OperationPlan.from_inputs(
        template=_read_json(Path(template))
        if template
        else {"goal": goal, "constraints": constraints},
        pre_report=inventory,
        approval=_read_json(_trusted_record(Path(approval))),
    )
    return plan, inventory


def load_plan(**inputs) -> OperationPlan | None:
    """Compatibility reader for callers needing only the frozen authorization ceiling."""
    return load_work_inputs(**inputs)[0]
