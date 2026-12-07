"""SQLite schema and in-place migrations for the console state store.

``StateStore`` keeps mutable console state in one SQLite database. This module
owns the DDL and the small migrations that upgrade databases created by older
console versions. ``initialize`` is idempotent: it creates missing tables and
indexes and adds missing columns without touching existing rows.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

Step = str | Callable[[sqlite3.Connection], None]


def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in db.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_missing_columns(
    db: sqlite3.Connection, table: str, statements: dict[str, str]
) -> None:
    existing = _columns(db, table)
    for name, statement in statements.items():
        if name not in existing:
            db.execute(statement)


def _migrate_alert_states(db: sqlite3.Connection) -> None:
    # A person's call on whether the alert was a real finding (true_positive)
    # or noise (false_positive); null until someone decides.
    if "verdict" not in _columns(db, "alert_states"):
        db.execute("ALTER TABLE alert_states ADD COLUMN verdict TEXT")
    if "assignee" not in _columns(db, "alert_states"):
        db.execute("ALTER TABLE alert_states ADD COLUMN assignee TEXT")


def _migrate_case_history(db: sqlite3.Connection) -> None:
    # What a history row is about, as data (a count, an old and a new title,
    # an alert id), so the console words it in its own language.
    if "detail" not in _columns(db, "case_history"):
        db.execute("ALTER TABLE case_history ADD COLUMN detail TEXT")
        # Rows written before: "3 alerts" in the note becomes {"count": 3}.
        db.execute(
            "UPDATE case_history SET detail = json_object('count', CAST(substr(note, 1, instr(note, ' ') - 1) AS INTEGER)), note = NULL "
            "WHERE action IN ('create', 'add_alerts') AND note GLOB '[0-9]* alerts'"
        )


def _migrate_custom_tools(db: sqlite3.Connection) -> None:
    _add_missing_columns(
        db,
        "custom_tools",
        {
            "kind": "ALTER TABLE custom_tools ADD COLUMN kind TEXT",
            "exec": "ALTER TABLE custom_tools ADD COLUMN exec TEXT",
        },
    )


def _migrate_audit_log(db: sqlite3.Connection) -> None:
    # A client-chosen id for the request that produced this row, so a retried request (a timed-out
    # instruction resent by the browser, a coordinator retry) never doubles the row it already wrote.
    if "request_id" not in _columns(db, "audit_log"):
        db.execute("ALTER TABLE audit_log ADD COLUMN request_id TEXT")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS audit_log_request_id ON audit_log(request_id) WHERE request_id IS NOT NULL")


def _migrate_registered_environments(db: sqlite3.Connection) -> None:
    _add_missing_columns(
        db,
        "registered_environments",
        {
            "excluded_hosts_json": "ALTER TABLE registered_environments ADD COLUMN excluded_hosts_json TEXT NOT NULL DEFAULT '[]'",
            "tenant": "ALTER TABLE registered_environments ADD COLUMN tenant TEXT",
            "asset_type": "ALTER TABLE registered_environments ADD COLUMN asset_type TEXT NOT NULL DEFAULT 'web-app'",
            "tags_json": "ALTER TABLE registered_environments ADD COLUMN tags_json TEXT NOT NULL DEFAULT '[]'",
            # What was agreed with the customer. A row from before these columns
            # is a lab environment with nothing agreed, so nothing starts to be
            # refused.
            "stage": "ALTER TABLE registered_environments ADD COLUMN stage TEXT NOT NULL DEFAULT 'lab'",
            "scope_json": "ALTER TABLE registered_environments ADD COLUMN scope_json TEXT NOT NULL DEFAULT '{}'",
            "approval_json": "ALTER TABLE registered_environments ADD COLUMN approval_json TEXT NOT NULL DEFAULT '{}'",
            "contacts_json": "ALTER TABLE registered_environments ADD COLUMN contacts_json TEXT NOT NULL DEFAULT '[]'",
            "updated_at": "ALTER TABLE registered_environments ADD COLUMN updated_at TEXT",
        },
    )


def _migrate_remediations(db: sqlite3.Connection) -> None:
    _add_missing_columns(
        db,
        "remediations",
        {"original_finding_id": "ALTER TABLE remediations ADD COLUMN original_finding_id TEXT"},
    )
    _add_missing_columns(
        db,
        "retests",
        {"retest_finding_id": "ALTER TABLE retests ADD COLUMN retest_finding_id TEXT"},
    )


def _migrate_environment_assets(db: sqlite3.Connection) -> None:
    _add_missing_columns(db, "environment_assets", {
        "discovery_source": "ALTER TABLE environment_assets ADD COLUMN discovery_source TEXT",
        "last_seen_at": "ALTER TABLE environment_assets ADD COLUMN last_seen_at TEXT",
        "updated_at": "ALTER TABLE environment_assets ADD COLUMN updated_at TEXT",
        "platform": "ALTER TABLE environment_assets ADD COLUMN platform TEXT",
    })
    if _columns(db, "environment_asset_interfaces"):
        db.execute(
            "UPDATE environment_assets SET platform = ("
            "SELECT platform FROM environment_asset_interfaces AS i "
            "WHERE i.environment_id=environment_assets.environment_id AND i.asset_id=environment_assets.id "
            "AND i.platform IS NOT NULL ORDER BY i.created_at LIMIT 1) "
            "WHERE platform IS NULL AND EXISTS ("
            "SELECT 1 FROM environment_asset_interfaces AS i "
            "WHERE i.environment_id=environment_assets.environment_id AND i.asset_id=environment_assets.id "
            "AND i.platform IS NOT NULL)"
        )


_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS coordinator_jobs (
        job_id TEXT PRIMARY KEY,
        idempotency_key TEXT NOT NULL UNIQUE,
        status TEXT NOT NULL,
        request_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS deleted_runs (
        run_id TEXT PRIMARY KEY,
        deleted_at TEXT NOT NULL
    )
    """,
    # Result artifacts are immutable evidence. A review is deliberately stored
    # beside them, so accepting or rejecting it never rewrites what the agent
    # submitted.
    """
    CREATE TABLE IF NOT EXISTS assessment_reviews (
        run_id TEXT PRIMARY KEY,
        status TEXT NOT NULL CHECK(status IN ('accepted', 'rejected')),
        note TEXT,
        reviewed_at TEXT NOT NULL,
        reviewed_by TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS remediations (
        remediation_id TEXT PRIMARY KEY,
        baseline_run_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        scope TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT,
        techniques_json TEXT NOT NULL,
        applied_at TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS retests (
        retest_id TEXT PRIMARY KEY,
        remediation_id TEXT NOT NULL REFERENCES remediations(remediation_id),
        retest_run_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (remediation_id, retest_run_id)
    )
    """,
    _migrate_remediations,
    """
    CREATE TABLE IF NOT EXISTS alert_states (
        alert_id TEXT PRIMARY KEY,
        status TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        updated_by TEXT NOT NULL
    )
    """,
    _migrate_alert_states,
    # Every change of an alert's review state, kept: what was done, by whom,
    # and when.
    """
    CREATE TABLE IF NOT EXISTS alert_history (
        history_id INTEGER PRIMARY KEY AUTOINCREMENT,
        alert_id TEXT NOT NULL,
        action TEXT NOT NULL,
        from_status TEXT NOT NULL,
        to_status TEXT NOT NULL,
        note TEXT,
        at TEXT NOT NULL,
        by TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS alert_history_alert ON alert_history(alert_id)",
    # A Case gathers alerts someone decided to look into. An alert belongs to
    # at most one Case.
    """
    CREATE TABLE IF NOT EXISTS cases (
        case_id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        description TEXT,
        severity TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        created_by TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS case_alerts (
        alert_id TEXT PRIMARY KEY,
        case_id TEXT NOT NULL REFERENCES cases(case_id),
        linked_at TEXT NOT NULL,
        linked_by TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS case_history (
        history_id INTEGER PRIMARY KEY AUTOINCREMENT,
        case_id TEXT NOT NULL REFERENCES cases(case_id),
        action TEXT NOT NULL,
        from_status TEXT,
        to_status TEXT,
        note TEXT,
        at TEXT NOT NULL,
        by TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS case_history_case ON case_history(case_id)",
    _migrate_case_history,
    """
    CREATE TABLE IF NOT EXISTS patch_events (
        patch_id TEXT PRIMARY KEY,
        environment TEXT NOT NULL,
        applied_at TEXT NOT NULL,
        note TEXT,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS patch_events_environment ON patch_events(environment, applied_at)",
    """
    CREATE TABLE IF NOT EXISTS patch_runs (
        patch_id TEXT NOT NULL,
        run_id TEXT NOT NULL,
        role TEXT NOT NULL,
        PRIMARY KEY (patch_id, run_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS custom_tools (
        name TEXT PRIMARY KEY,
        description TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS harness_versions (
        environment TEXT NOT NULL,
        version INTEGER NOT NULL,
        components TEXT NOT NULL,
        note TEXT,
        created_at TEXT NOT NULL,
        PRIMARY KEY (environment, version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS harness_templates (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        blurb TEXT,
        components TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS eval_cases (
        id TEXT PRIMARY KEY,
        environment TEXT NOT NULL,
        question TEXT NOT NULL,
        rules TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (environment, question)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS eval_runs (
        id TEXT PRIMARY KEY,
        environment TEXT NOT NULL,
        created_at TEXT NOT NULL,
        harness_version INTEGER,
        harness_label TEXT NOT NULL,
        components TEXT NOT NULL,
        summary TEXT NOT NULL,
        results TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS eval_runs_environment ON eval_runs(environment, created_at)",
    "CREATE TABLE IF NOT EXISTS harness_active (environment TEXT PRIMARY KEY, version INTEGER NOT NULL)",
    _migrate_custom_tools,
    """
    CREATE TABLE IF NOT EXISTS tool_settings (
        name TEXT PRIMARY KEY,
        enabled INTEGER NOT NULL DEFAULT 1,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS environment_tool_settings (
        environment TEXT NOT NULL,
        name TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (environment, name)
    )
    """,
    # Per-weakness PoC links: manually attached evidence or notes. Auto-detected
    # PoC (proof bundle + evidence dir) is computed at query time and not stored
    # here.
    """
    CREATE TABLE IF NOT EXISTS weakness_poc (
        poc_id    INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id    TEXT NOT NULL,
        cwe_id    TEXT NOT NULL,
        kind      TEXT NOT NULL CHECK(kind IN ('artifact', 'note')),
        value     TEXT NOT NULL,
        linked_at TEXT NOT NULL,
        linked_by TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS weakness_poc_run ON weakness_poc(run_id, cwe_id)",
    """
    CREATE TABLE IF NOT EXISTS weakness_reviews (
        run_id TEXT NOT NULL,
        cwe_id TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('accepted', 'rejected')),
        note TEXT,
        reviewed_at TEXT NOT NULL,
        reviewed_by TEXT NOT NULL,
        PRIMARY KEY (run_id, cwe_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS weakness_reviews_run ON weakness_reviews(run_id)",
    """
    CREATE TABLE IF NOT EXISTS run_memory_index_status (
        run_id TEXT PRIMARY KEY,
        status TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        indexed INTEGER NOT NULL DEFAULT 0,
        error TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS run_memory_curation_status (
        run_id TEXT PRIMARY KEY,
        environment TEXT NOT NULL,
        status TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        model TEXT,
        candidate_count INTEGER NOT NULL DEFAULT 0,
        error TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS rmcs_env ON run_memory_curation_status(environment, updated_at DESC)",
    # The RoE verdict an AI judged for a finished Run, one row per Run: who judged it, and the verdict with its findings.
    """
    CREATE TABLE IF NOT EXISTS run_roe_judgements (
        run_id TEXT PRIMARY KEY,
        status TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        mode TEXT,
        model TEXT,
        roe_compliant INTEGER,
        violation_count INTEGER NOT NULL DEFAULT 0,
        reach TEXT,
        verdict_json TEXT,
        error TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    # The closing report an AI wrote for a finished Run, one row per Run. What the Run left on the target is computed from the Gateway's requests
    # each time it is read, so only the report is kept.
    """
    CREATE TABLE IF NOT EXISTS run_wrapups (
        run_id TEXT PRIMARY KEY,
        status TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        mode TEXT,
        model TEXT,
        report_json TEXT,
        error TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    # What the memory gave a job when it started (one row per job, the same text
    # to each of its Runs), and which Runs the job turned out to be.
    """
    CREATE TABLE IF NOT EXISTS memory_injections (
        job_id TEXT PRIMARY KEY,
        environment TEXT NOT NULL,
        scenario TEXT,
        harness_version INTEGER,
        query_source TEXT NOT NULL,
        query TEXT NOT NULL,
        chunks_json TEXT NOT NULL,
        prompt_chars INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS memory_injections_env ON memory_injections(environment, created_at DESC)",
    "CREATE TABLE IF NOT EXISTS memory_injection_runs (run_id TEXT PRIMARY KEY, job_id TEXT NOT NULL)",
    # When the console is to stop a job's Runs while they go, and why it stopped
    # one (a Run is stopped for a reason at most once).
    "CREATE TABLE IF NOT EXISTS job_stop_rules (job_id TEXT PRIMARY KEY, rules_json TEXT NOT NULL)",
    # A name and tags a Run was given when it was started (kept per job, then
    # per Run once the job's Runs are known), settings saved to start from
    # again, and Runs to start at a chosen time.
    "CREATE TABLE IF NOT EXISTS job_labels (job_id TEXT PRIMARY KEY, label TEXT, tags_json TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS run_labels (run_id TEXT PRIMARY KEY, job_id TEXT NOT NULL)",
    # Jobs started with the assessment confirmed by the console itself, and the Runs of those jobs once they are known.
    "CREATE TABLE IF NOT EXISTS job_auto_review (job_id TEXT PRIMARY KEY)",
    "CREATE TABLE IF NOT EXISTS run_auto_review (run_id TEXT PRIMARY KEY, job_id TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS run_presets (name TEXT PRIMARY KEY, snapshot_json TEXT NOT NULL, updated_at TEXT NOT NULL)",
    """
    CREATE TABLE IF NOT EXISTS run_schedules (
        schedule_id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, "when" TEXT NOT NULL, requests_json TEXT NOT NULL,
        snapshot_json TEXT NOT NULL DEFAULT '{}',
        enabled INTEGER NOT NULL DEFAULT 1, next_at TEXT, last_run_at TEXT, last_job_ids TEXT NOT NULL DEFAULT '[]', last_error TEXT, created_at TEXT NOT NULL
    )
    """,
    "CREATE TABLE IF NOT EXISTS run_stops (run_id TEXT PRIMARY KEY, job_id TEXT NOT NULL, reason TEXT NOT NULL, at TEXT NOT NULL)",
    # What was done to an environment, and who did it. Rows are only ever added;
    # each carries the hash of the one before it (backend/audit.py).
    """
    CREATE TABLE IF NOT EXISTS audit_log (
        seq INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        actor TEXT NOT NULL,
        action TEXT NOT NULL,
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        changes TEXT NOT NULL,
        detail TEXT NOT NULL,
        prev_hash TEXT NOT NULL,
        hash TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS audit_log_entity ON audit_log(entity_type, entity_id, seq)",
    _migrate_audit_log,
    # Outbound notifications (backend/notify.py, notifier.py). A channel is a
    # destination with its own filter; an event is an alert seen once
    # (`alert_id` is unique, so a rescan never sends it twice); a delivery is
    # one event on its way to one channel.
    "CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    """
    CREATE TABLE IF NOT EXISTS notification_channels (
        channel_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL,
        enabled INTEGER NOT NULL,
        config TEXT NOT NULL,
        mode TEXT NOT NULL,
        filter TEXT NOT NULL,
        rate_per_min INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS notification_events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        alert_id TEXT NOT NULL UNIQUE,
        snapshot TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS notification_deliveries (
        delivery_id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        state TEXT NOT NULL,
        attempts INTEGER NOT NULL,
        next_attempt_at TEXT NOT NULL,
        last_error TEXT NOT NULL,
        created_at TEXT NOT NULL,
        sent_at TEXT,
        UNIQUE(event_id, channel_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS notification_deliveries_due ON notification_deliveries(channel_id, state, next_attempt_at)",
    # Findings kept to be reused in other reports (Ghostwriter's findings
    # library, Dradis's Issue Library, SysReptor's finding templates).
    """
    CREATE TABLE IF NOT EXISTS report_library (
        library_id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        finding TEXT NOT NULL,
        source_run TEXT,
        created_at TEXT NOT NULL,
        created_by TEXT NOT NULL
    )
    """,
    # The report of a Run: the current document (one row, `revision` counts its
    # saves) and the versions someone chose to keep.
    """
    CREATE TABLE IF NOT EXISTS run_reports (
        run_id TEXT PRIMARY KEY,
        revision INTEGER NOT NULL,
        doc TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        updated_by TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS run_report_versions (
        run_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        description TEXT NOT NULL,
        doc TEXT NOT NULL,
        created_at TEXT NOT NULL,
        created_by TEXT NOT NULL,
        PRIMARY KEY (run_id, version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS registered_environments (
        name TEXT PRIMARY KEY,
        base_url TEXT NOT NULL,
        description TEXT,
        excluded_hosts_json TEXT NOT NULL DEFAULT '[]',
        tenant TEXT,
        asset_type TEXT NOT NULL DEFAULT 'web-app',
        tags_json TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS scenario_builder_drafts (
        id TEXT PRIMARY KEY,
        environment_id TEXT NOT NULL,
        document_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS published_scenarios (
        id TEXT PRIMARY KEY,
        document_json TEXT NOT NULL,
        published_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS scenario_control_links (
        scenario_id TEXT PRIMARY KEY,
        control_ids_json TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS environment_assets (
        environment_id TEXT NOT NULL,
        id TEXT NOT NULL,
        name TEXT NOT NULL,
        asset_type TEXT NOT NULL,
        address TEXT,
        description TEXT,
        created_at TEXT NOT NULL,
        discovery_source TEXT,
        last_seen_at TEXT,
        updated_at TEXT,
        platform TEXT,
        PRIMARY KEY (environment_id, id)
    )
    """,
    _migrate_environment_assets,
    """
    CREATE TABLE IF NOT EXISTS environment_asset_interfaces (
        environment_id TEXT NOT NULL,
        asset_id TEXT NOT NULL,
        id TEXT NOT NULL,
        name TEXT NOT NULL,
        mac_address TEXT,
        platform TEXT,
        created_at TEXT NOT NULL,
        PRIMARY KEY (environment_id, asset_id, id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS environment_asset_ip_addresses (
        environment_id TEXT NOT NULL,
        asset_id TEXT NOT NULL,
        id TEXT NOT NULL,
        address TEXT NOT NULL,
        interface_id TEXT,
        is_primary INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        PRIMARY KEY (environment_id, asset_id, id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS environment_asset_links (
        environment_id TEXT NOT NULL,
        id TEXT NOT NULL,
        from_asset_id TEXT NOT NULL,
        to_asset_id TEXT NOT NULL,
        label TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (environment_id, id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS environment_discovery_status (
        environment_id TEXT NOT NULL,
        provider TEXT NOT NULL,
        parent_asset_id TEXT NOT NULL DEFAULT '',
        attempted_at TEXT NOT NULL,
        outcome TEXT NOT NULL CHECK(outcome IN ('success', 'error')),
        candidate_count INTEGER NOT NULL DEFAULT 0,
        error TEXT,
        PRIMARY KEY (environment_id, provider, parent_asset_id)
    )
    """,
    _migrate_registered_environments,
    # Manual status overrides for environment-level findings (CWE-level). The
    # derived status (from run data) is replaced by this when present.
    """
    CREATE TABLE IF NOT EXISTS finding_status_overrides (
        environment TEXT NOT NULL,
        cwe_id      TEXT NOT NULL,
        status      TEXT NOT NULL CHECK(status IN ('open','fixed','awaiting_retest','not_reached','unmeasured')),
        note        TEXT,
        updated_at  TEXT NOT NULL,
        updated_by  TEXT NOT NULL,
        PRIMARY KEY (environment, cwe_id)
    )
    """,
)


def initialize(db: sqlite3.Connection) -> None:
    """Create missing tables/indexes and apply pending column migrations."""

    for step in _STEPS:
        if isinstance(step, str):
            db.execute(step)
        else:
            step(db)
