"""ARTEX task, goal, intent and exploration state in Python.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
db/tasks.go, db/exploration.go, server/manager.go (GNU AGPL v3).
"""
from __future__ import annotations

import sqlite3
import time
import json
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import replace
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from tempera.intents.scheduling import (
    MAX_SEMANTIC_FAILURES, score_intent, semantic_action_signature, vulnerability_class,
)
from tempera.storage import objective_ledger as ledger

_TERMINAL = ('done', 'failed', 'timeout')
_MAX_SOURCE_TASKS = 8
_SEVERITY_RANK = {'low': 1, 'medium': 2, 'high': 3, 'critical': 4}
_SCHEMA = '''
CREATE TABLE IF NOT EXISTS templates (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, goal TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS explorations (id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY, exploration_id INTEGER NOT NULL UNIQUE REFERENCES explorations(id),
    description TEXT NOT NULL, goal TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'created',
    queued INTEGER NOT NULL DEFAULT 0, queue_mode TEXT NOT NULL DEFAULT '',
    admitted INTEGER NOT NULL DEFAULT 0, bootstrapped INTEGER NOT NULL DEFAULT 0,
    worker_revision INTEGER NOT NULL DEFAULT 0, planner_revision INTEGER NOT NULL DEFAULT 0,
    pause_generation INTEGER NOT NULL DEFAULT 0,
    timeout_seconds INTEGER NOT NULL DEFAULT 0,
    first_run_at REAL, deadline_at REAL,
    settling INTEGER NOT NULL DEFAULT 0,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS task_relations (
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    source_task_id INTEGER NOT NULL REFERENCES tasks(id),
    PRIMARY KEY(task_id, source_task_id), CHECK(task_id <> source_task_id)
);
CREATE TABLE IF NOT EXISTS nodes (
    id INTEGER PRIMARY KEY, exploration_id INTEGER NOT NULL REFERENCES explorations(id),
    kind TEXT NOT NULL, state TEXT NOT NULL, text TEXT NOT NULL, origin TEXT NOT NULL,
    owner TEXT, completed_at TEXT, priority INTEGER NOT NULL DEFAULT 0,
    status_reason TEXT
);
CREATE TABLE IF NOT EXISTS intent_contracts (
    node_id INTEGER PRIMARY KEY REFERENCES nodes(id),
    intent_id TEXT NOT NULL,
    asset_scope TEXT NOT NULL DEFAULT '[]',
    methodology TEXT NOT NULL DEFAULT '{}',
    methodology_id TEXT,
    methodology_version TEXT,
    completion_conditions TEXT NOT NULL DEFAULT '[]',
    required_evidence TEXT NOT NULL DEFAULT '[]',
    roe_snapshot TEXT NOT NULL DEFAULT '{}',
    resource_constraints TEXT NOT NULL DEFAULT '[]',
    plan_version TEXT NOT NULL DEFAULT '1',
    objective_id TEXT,
    covers TEXT NOT NULL DEFAULT '[]',
    attack_phase TEXT NOT NULL DEFAULT 'analysis'
);
-- An objective is a customer goal. Its open/met state lives on the goal node; these rows add the
-- approved scope, required coverage and completion conditions, so no second state store exists.
CREATE TABLE IF NOT EXISTS objectives (
    node_id INTEGER PRIMARY KEY REFERENCES nodes(id),
    objective_id TEXT NOT NULL UNIQUE,
    asset_scope TEXT NOT NULL DEFAULT '[]',
    completion_conditions TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS objective_coverage (
    node_id INTEGER NOT NULL REFERENCES objectives(node_id),
    item TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'open',
    intent_node_id INTEGER REFERENCES nodes(id),
    evidence_refs TEXT NOT NULL DEFAULT '[]',
    covered_at TEXT,
    PRIMARY KEY(node_id, item)
);
-- A held lease keeps two intents that share a resource from running together.
-- state 'unknown' = the holder ended with an action in doubt; it is never released automatically.
CREATE TABLE IF NOT EXISTS resource_leases (
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    resource TEXT NOT NULL,
    node_id INTEGER NOT NULL REFERENCES nodes(id),
    owner TEXT,
    state TEXT NOT NULL DEFAULT 'held',
    acquired_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(task_id, resource)
);
CREATE TABLE IF NOT EXISTS scheduling_decisions (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    node_id INTEGER NOT NULL REFERENCES nodes(id),
    owner TEXT, score REAL NOT NULL, detail TEXT NOT NULL,
    decided_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
-- The Verification Agent's last report per intent: what the Strategy Agent is shown after a refusal, and the
-- semantic verdict keyed by the observations it was based on, so the same evidence is never judged by a model twice.
CREATE TABLE IF NOT EXISTS verification_reports (
    node_id INTEGER PRIMARY KEY REFERENCES nodes(id),
    basis TEXT, semantic TEXT, feedback TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS edges (
    source INTEGER NOT NULL REFERENCES nodes(id), relation TEXT NOT NULL,
    target INTEGER NOT NULL REFERENCES nodes(id), PRIMARY KEY(source, relation, target)
);
CREATE TABLE IF NOT EXISTS constraints (
    id INTEGER PRIMARY KEY, exploration_id INTEGER NOT NULL REFERENCES explorations(id),
    kind TEXT NOT NULL CHECK(kind IN ('allow', 'deny')), text TEXT NOT NULL, origin TEXT NOT NULL
);
-- What the operator said to a running task, and how far it got: queued (received) -> processing (handed to Strategy) ->
-- applied (Strategy's plan was committed) | rejected (policy or an invalid plan) | failed (Strategy could not answer).
CREATE TABLE IF NOT EXISTS operator_instructions (
    id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), text TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued', reason TEXT, source TEXT NOT NULL DEFAULT 'operator',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, processing_at TEXT, finished_at TEXT,
    intent_ids TEXT NOT NULL DEFAULT '[]', superseded_intent_ids TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS action_attempts (
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    action_key TEXT NOT NULL,
    intent_id INTEGER REFERENCES nodes(id), owner TEXT,
    status TEXT NOT NULL DEFAULT 'reserved',
    pause_generation INTEGER NOT NULL DEFAULT 0,
    status_code INTEGER,
    PRIMARY KEY(task_id, action_key)
);
CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, asset_key TEXT NOT NULL,
    UNIQUE(kind, asset_key)
);
CREATE TABLE IF NOT EXISTS task_asset_links (
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    asset_id INTEGER NOT NULL REFERENCES assets(id),
    source TEXT NOT NULL, source_summary TEXT NOT NULL DEFAULT '',
    source_node_id INTEGER REFERENCES nodes(id),
    PRIMARY KEY(task_id, asset_id)
);
CREATE TABLE IF NOT EXISTS node_assets (
    node_id INTEGER NOT NULL REFERENCES nodes(id),
    asset_id INTEGER NOT NULL REFERENCES assets(id),
    PRIMARY KEY(node_id, asset_id)
);
CREATE TABLE IF NOT EXISTS task_scopes (
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    kind TEXT NOT NULL, scope_value TEXT NOT NULL,
    source TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(task_id, kind, scope_value)
);
CREATE TABLE IF NOT EXISTS evidence_objects (
    sha256 TEXT PRIMARY KEY, byte_length INTEGER NOT NULL,
    CHECK(byte_length >= 0)
);
CREATE TABLE IF NOT EXISTS finding_records (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    node_id INTEGER NOT NULL UNIQUE REFERENCES nodes(id),
    name TEXT NOT NULL, severity TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', summary TEXT NOT NULL,
    evidence_version INTEGER NOT NULL DEFAULT 1,
    cwe_id TEXT,
    cvss_vector TEXT,
    cvss_rationale TEXT
);
CREATE TABLE IF NOT EXISTS finding_evidence (
    finding_id INTEGER NOT NULL REFERENCES finding_records(id),
    sha256 TEXT NOT NULL REFERENCES evidence_objects(sha256),
    role TEXT NOT NULL, position INTEGER NOT NULL,
    PRIMARY KEY(finding_id, sha256)
);
CREATE TABLE IF NOT EXISTS finding_assets (
    finding_id INTEGER NOT NULL REFERENCES finding_records(id),
    asset_id INTEGER NOT NULL REFERENCES assets(id),
    PRIMARY KEY(finding_id, asset_id)
);
CREATE TABLE IF NOT EXISTS notification_events (
    id INTEGER PRIMARY KEY, finding_id INTEGER NOT NULL REFERENCES finding_records(id),
    kind TEXT NOT NULL, name TEXT NOT NULL, severity TEXT NOT NULL,
    status TEXT NOT NULL, summary TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS notification_deliveries (
    id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES notification_events(id),
    channel_key TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0, next_at REAL NOT NULL DEFAULT 0,
    lease_token TEXT, lease_until REAL, last_error TEXT NOT NULL DEFAULT '',
    UNIQUE(event_id, channel_key)
);
CREATE TABLE IF NOT EXISTS asset_enrichment_jobs (
    id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id),
    asset_id INTEGER NOT NULL REFERENCES assets(id), kind TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
    lease_until REAL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TEXT, UNIQUE(task_id,asset_id,kind)
);
CREATE TABLE IF NOT EXISTS asset_edges (
    source_asset_id INTEGER NOT NULL REFERENCES assets(id),
    target_asset_id INTEGER NOT NULL REFERENCES assets(id),
    relation TEXT NOT NULL, task_id INTEGER NOT NULL REFERENCES tasks(id),
    observed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(source_asset_id,target_asset_id,relation,task_id)
);
CREATE TRIGGER IF NOT EXISTS notification_finding_created
AFTER INSERT ON finding_records BEGIN
    INSERT INTO notification_events(finding_id,kind,name,severity,status,summary)
    VALUES(NEW.id,'finding_created',NEW.name,NEW.severity,NEW.status,NEW.summary);
END;
CREATE TRIGGER IF NOT EXISTS notification_finding_status_changed
AFTER UPDATE OF status ON finding_records WHEN NEW.status<>OLD.status BEGIN
    INSERT INTO notification_events(finding_id,kind,name,severity,status,summary)
    VALUES(NEW.id,'finding_status_changed',NEW.name,NEW.severity,NEW.status,NEW.summary);
END;
'''


LIMIT_ORDER = ('policy', 'product_capability', 'execution_error', 'insufficient_observation')


def _assessment_limits(goal, concluded, scope_refused, capability_refused, execution_errors):
    """What kept an unfinished goal from being established, as separate kinds (never merged into one 'inconclusive'):
    policy (the operator's scope/RoE refused something), product_capability (it needs something this product does not offer),
    execution_error (a Worker failed), insufficient_observation (what was observed does not settle it). Empty when the goal
    is met or abandoned, or is still being worked on."""
    if goal['state'] in ('met', 'abandoned'):
        return []
    found = set()
    if goal.get('assessment_state') == 'policy_limited' or scope_refused:
        found.add('policy')
    if capability_refused:
        found.add('product_capability')
    if execution_errors:
        found.add('execution_error')
    if concluded and goal.get('assessment_state') in ('inconclusive', 'partially_met'):
        found.add('insufficient_observation')
    return [kind for kind in LIMIT_ORDER if kind in found]


def _basis_without_limit(goal):
    return {'met': 'established', 'abandoned': 'not_met'}.get(goal['state'])


def _assessment_reason(goal, objective, claim, policy_blocked, failures=None, scope_refused=(), capability_refused=()):
    """Why a goal is in its assessment state, from what is recorded: never inferred from a finding count."""
    if goal['state'] == 'met':
        return 'goal_claim_verified' if claim and claim.get('verdict') == 'verified' else 'agreed_coverage_complete'
    if goal['state'] == 'abandoned':
        return 'abandoned'
    gaps = (objective or {}).get('gaps') or []
    if gaps:
        # The current gaps, not the ones a claim was refused for earlier (coverage may have advanced since).
        last = f"; last claim: {claim.get('verdict')}:{claim.get('reason')}" if claim else ''
        return 'coverage_gaps: ' + ', '.join(gaps[:8]) + last
    if capability_refused and goal.get('assessment_state') != 'policy_limited':
        # What the goal needs includes something this product does not offer: a product limit, not a policy decision.
        last = f"; last claim: {claim.get('verdict')}:{claim.get('reason')}" if claim else ''
        return (f"product_capability: {len(capability_refused)} requested action(s) are outside what this product supports"
                f" and were not run (e.g. {capability_refused[0]})" + last)
    if scope_refused and goal.get('assessment_state') == 'policy_limited':
        # The operator's own scope kept part of the goal from being checked: a policy limit, not a failed or unfinished check.
        last = f"; last claim: {claim.get('verdict')}:{claim.get('reason')}" if claim else ''
        return (f"operator_scope: {len(scope_refused)} requested read(s) outside the approved scope were refused and not run"
                f" (e.g. {scope_refused[0]})" + last)
    if claim:
        missing = claim.get('missing') or []
        return f"claim_{claim.get('verdict')}:{claim.get('reason')}" + (f" (missing: {', '.join(map(str, missing[:4]))})"
                                                                        if missing else '')
    if goal.get('assessment_state') == 'policy_limited':
        return f'policy_blocked_actions: {policy_blocked}'
    if failures:
        return 'no_completion_claim; blocked: ' + ', '.join(f'{k}={v}' for k, v in failures.items())
    return 'no_completion_claim'


def read_label(summary) -> str:
    """`GET http://host/path` for a stored read intent; the text itself when it is not one."""
    try:
        value = json.loads(summary)
        if isinstance(value, dict) and value.get('kind') == 'unsupported_tool':
            return f"tool {value.get('tool')}"[:200]
        if isinstance(value, dict) and isinstance(value.get('url'), str):
            method = value.get('method') if isinstance(value.get('method'), str) and value.get('method') else 'GET'
            return f"{method.upper()[:12]} {value['url']}"[:200]
    except (TypeError, ValueError):
        pass
    return str(summary)[:200]


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('expected nonempty text')
    return value.strip()


class TaskStore:
    """Own ARTEX-style task state without importing the old execution runtime."""

    def __init__(self, path: Path, *, readonly=False):
        self.path = Path(path)
        self.readonly = readonly
        self._wal_initialized = False
        if readonly:
            return
        with self._connect() as db:
            # executescript commits before running its SQL. Start a transaction
            # inside the script so migrations also hold the writer lock.
            db.executescript('BEGIN IMMEDIATE;\n' + _SCHEMA)
            # Earlier task databases predate priority-ordered frontier claims.
            columns = {row[1] for row in db.execute('PRAGMA table_info(nodes)')}
            if 'priority' not in columns:
                db.execute('ALTER TABLE nodes ADD COLUMN priority INTEGER NOT NULL DEFAULT 0')
            if 'status_reason' not in columns:
                db.execute('ALTER TABLE nodes ADD COLUMN status_reason TEXT')
            action_columns = {row[1] for row in db.execute('PRAGMA table_info(action_attempts)')}
            if 'intent_id' not in action_columns:
                db.execute('ALTER TABLE action_attempts ADD COLUMN intent_id INTEGER REFERENCES nodes(id)')
            if 'owner' not in action_columns:
                db.execute('ALTER TABLE action_attempts ADD COLUMN owner TEXT')
            if 'pause_generation' not in action_columns:
                db.execute('ALTER TABLE action_attempts ADD COLUMN pause_generation INTEGER NOT NULL DEFAULT 0')
            task_columns = {row[1] for row in db.execute('PRAGMA table_info(tasks)')}
            if 'worker_revision' not in task_columns:
                db.execute('ALTER TABLE tasks ADD COLUMN worker_revision INTEGER NOT NULL DEFAULT 0')
            if 'planner_revision' not in task_columns:
                db.execute('ALTER TABLE tasks ADD COLUMN planner_revision INTEGER NOT NULL DEFAULT 0')
            if 'pause_generation' not in task_columns:
                db.execute('ALTER TABLE tasks ADD COLUMN pause_generation INTEGER NOT NULL DEFAULT 0')
            if 'timeout_seconds' not in task_columns:
                db.execute('ALTER TABLE tasks ADD COLUMN timeout_seconds INTEGER NOT NULL DEFAULT 0')
            if 'first_run_at' not in task_columns:
                db.execute('ALTER TABLE tasks ADD COLUMN first_run_at REAL')
            if 'deadline_at' not in task_columns:
                db.execute('ALTER TABLE tasks ADD COLUMN deadline_at REAL')
            if 'settling' not in task_columns:
                db.execute('ALTER TABLE tasks ADD COLUMN settling INTEGER NOT NULL DEFAULT 0')
            finding_columns = {row[1] for row in db.execute('PRAGMA table_info(finding_records)')}
            if 'cwe_id' not in finding_columns:
                db.execute('ALTER TABLE finding_records ADD COLUMN cwe_id TEXT')
            for column in ('cvss_vector', 'cvss_rationale'):
                if column not in finding_columns:
                    db.execute(f'ALTER TABLE finding_records ADD COLUMN {column} TEXT')
            template_columns = {row[1] for row in db.execute('PRAGMA table_info(templates)')}
            if 'created_at' not in template_columns:
                db.execute("ALTER TABLE templates ADD COLUMN created_at TEXT NOT NULL DEFAULT ''")
                db.execute("UPDATE templates SET created_at=CURRENT_TIMESTAMP WHERE created_at=''")
            if 'updated_at' not in template_columns:
                db.execute("ALTER TABLE templates ADD COLUMN updated_at TEXT NOT NULL DEFAULT ''")
                db.execute("UPDATE templates SET updated_at=created_at WHERE updated_at=''")
            enrichment_columns = {row[1] for row in db.execute(
                'PRAGMA table_info(asset_enrichment_jobs)')}
            if 'lease_until' not in enrichment_columns:
                db.execute('ALTER TABLE asset_enrichment_jobs ADD COLUMN lease_until REAL')
            contract_columns = {row[1] for row in db.execute('PRAGMA table_info(intent_contracts)')}
            if 'methodology_id' not in contract_columns:
                db.execute('ALTER TABLE intent_contracts ADD COLUMN methodology_id TEXT')
            if 'methodology_version' not in contract_columns:
                db.execute('ALTER TABLE intent_contracts ADD COLUMN methodology_version TEXT')
            if 'objective_id' not in contract_columns:
                db.execute('ALTER TABLE intent_contracts ADD COLUMN objective_id TEXT')
            if 'covers' not in contract_columns:
                db.execute("ALTER TABLE intent_contracts ADD COLUMN covers TEXT NOT NULL DEFAULT '[]'")
            if 'attack_phase' not in contract_columns:
                db.execute("ALTER TABLE intent_contracts ADD COLUMN attack_phase TEXT NOT NULL DEFAULT 'analysis'")
            for row in db.execute(
                    'SELECT node_id, methodology FROM intent_contracts '
                    'WHERE methodology_id IS NULL OR methodology_version IS NULL'):
                try:
                    methodology = json.loads(row['methodology'])
                except (TypeError, ValueError, KeyError):
                    methodology = {}
                if not isinstance(methodology, dict):
                    methodology = {}
                db.execute(
                    'UPDATE intent_contracts SET methodology_id=?,methodology_version=? '
                    'WHERE node_id=?',
                    (methodology.get('id'), methodology.get('version'), row['node_id']),
                )

    @contextmanager
    def _connect(self, *, write=True):
        if self.readonly and write:
            raise ValueError('task store is read-only')
        database = self.path.resolve().as_uri() + '?mode=ro' if self.readonly else self.path
        with closing(sqlite3.connect(database, uri=self.readonly)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA busy_timeout=10000')
            if write and not self._wal_initialized:
                try:
                    db.execute('PRAGMA journal_mode=WAL')
                    db.execute('PRAGMA synchronous=NORMAL')
                except sqlite3.OperationalError:
                    pass
                self._wal_initialized = True
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db

    @staticmethod
    def _task(db, task_id):
        row = db.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
        if row is None:
            raise ValueError('unknown task')
        return row

    @staticmethod
    def _node(db, exploration, kind, state, text, origin, priority=0):
        return db.execute('INSERT INTO nodes(exploration_id,kind,state,text,origin,priority) VALUES(?,?,?,?,?,?)',
                          (exploration, kind, state, text, origin, priority)).lastrowid

    @staticmethod
    def _origin(db, exploration):
        return db.execute("SELECT id FROM nodes WHERE exploration_id=? AND state='origin'",
                          (exploration,)).fetchone()[0]

    @staticmethod
    def _contract_text(value, *, field, allow_empty=False):
        if value is None and allow_empty:
            return None
        if not isinstance(value, str) or (not allow_empty and not value.strip()):
            raise ValueError(f'intent {field} must be nonempty text')
        value = value.strip()
        if len(value) > 256:
            raise ValueError(f'intent {field} is too long')
        return value

    @classmethod
    def _contract_list(cls, value, *, field):
        if value is None:
            return ()
        if not isinstance(value, (list, tuple)) or any(
                not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError(f'intent {field} must be a list of nonempty strings')
        values = tuple(item.strip() for item in value)
        if len(values) != len(set(values)):
            raise ValueError(f'intent {field} must not contain duplicates')
        return values

    @classmethod
    def _contract_payload(cls, request):
        depends_on = tuple(getattr(request, 'depends_on', ()) or ())
        if any((type(item) not in (int, str)) or (isinstance(item, str) and not item.strip())
               for item in depends_on):
            raise ValueError('intent depends_on must contain node IDs or nonempty intent IDs')
        if len(depends_on) != len(set(depends_on)):
            raise ValueError('intent dependencies must be distinct')
        intent_id = cls._contract_text(getattr(request, 'intent_id', None), field='intent_id', allow_empty=True)
        asset_scope = cls._contract_list(getattr(request, 'asset_scope', ()), field='asset_scope')
        completion = cls._contract_list(getattr(request, 'completion_conditions', ()), field='completion_conditions')
        evidence = cls._contract_list(getattr(request, 'required_evidence', ()), field='required_evidence')
        resources = cls._contract_list(getattr(request, 'resource_constraints', ()), field='resource_constraints')
        methodology_id = cls._contract_text(getattr(request, 'methodology_id', None), field='methodology_id', allow_empty=True)
        methodology_version = cls._contract_text(getattr(request, 'methodology_version', None), field='methodology_version', allow_empty=True)
        roe_snapshot = getattr(request, 'roe_snapshot', None)
        if roe_snapshot is None:
            roe_snapshot = {}
        if not isinstance(roe_snapshot, dict):
            raise ValueError('intent roe_snapshot must be a mapping')
        plan_version = cls._contract_text(getattr(request, 'plan_version', '1'), field='plan_version')
        objective_id = cls._contract_text(getattr(request, 'objective_id', None), field='objective_id', allow_empty=True)
        covers = cls._contract_list(getattr(request, 'covers', ()), field='covers')
        attack_phase = cls._contract_text(getattr(request, 'attack_phase', 'analysis'), field='attack_phase')
        return {
            'objective_id': objective_id,
            'covers': covers,
            'attack_phase': attack_phase,
            'intent_id': intent_id,
            'depends_on': depends_on,
            'asset_scope': asset_scope,
            'methodology': {key: value for key, value in (
                ('id', methodology_id), ('version', methodology_version)) if value is not None},
            'completion_conditions': completion,
            'required_evidence': evidence,
            'roe_snapshot': roe_snapshot,
            'resource_constraints': resources,
            'plan_version': plan_version,
        }

    @staticmethod
    def _insert_contract(db, node_id, payload):
        db.execute(
            'INSERT INTO intent_contracts '
            '(node_id,intent_id,asset_scope,methodology,methodology_id,methodology_version,'
            'completion_conditions,required_evidence,roe_snapshot,resource_constraints,plan_version,'
            'objective_id,covers,attack_phase) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (node_id, payload['intent_id'], json.dumps(payload['asset_scope'], ensure_ascii=False),
             json.dumps(payload['methodology'], ensure_ascii=False),
             payload['methodology'].get('id'), payload['methodology'].get('version'),
             json.dumps(payload['completion_conditions'], ensure_ascii=False),
             json.dumps(payload['required_evidence'], ensure_ascii=False),
             json.dumps(payload['roe_snapshot'], ensure_ascii=False),
             json.dumps(payload['resource_constraints'], ensure_ascii=False),
             payload['plan_version'], payload.get('objective_id'),
             json.dumps(payload.get('covers', ()), ensure_ascii=False), payload.get('attack_phase', 'analysis')),
        )

    @staticmethod
    def _contract_view(row):
        def decode(name, fallback):
            try:
                value = json.loads(row[name])
            except (KeyError, TypeError, ValueError):
                return fallback
            return value
        methodology = decode('methodology', {})
        methodology_id = row['methodology_id'] if 'methodology_id' in row.keys() else None
        methodology_version = row['methodology_version'] if 'methodology_version' in row.keys() else None
        if methodology_id is None and isinstance(methodology, dict):
            methodology_id = methodology.get('id')
        if methodology_version is None and isinstance(methodology, dict):
            methodology_version = methodology.get('version')
        return {
            'intent_id': row['intent_id'],
            'asset_scope': decode('asset_scope', []),
            'methodology': methodology,
            'methodology_id': methodology_id,
            'methodology_version': methodology_version,
            'completion_conditions': decode('completion_conditions', []),
            'required_evidence': decode('required_evidence', []),
            'roe_snapshot': decode('roe_snapshot', {}),
            'resource_constraints': decode('resource_constraints', []),
            'plan_version': row['plan_version'],
            'objective_id': row['objective_id'] if 'objective_id' in row.keys() else None,
            'covers': decode('covers', []),
            'attack_phase': row['attack_phase'] if 'attack_phase' in row.keys() else 'analysis',
        }

    def add_template(self, name, description, goal):
        name, description, goal = self._template_fields(name, description, goal)
        with self._connect() as db:
            self._check_template_name(db, name)
            return db.execute('INSERT INTO templates(name,description,goal) VALUES(?,?,?)',
                              (name, description, goal)).lastrowid

    @staticmethod
    def _template_fields(name, description, goal):
        if not all(isinstance(item, str) for item in (name, description, goal)):
            raise ValueError('template fields must be text')
        normalized = (' '.join(name.split()), description.strip(), goal.strip())
        for field, value, limit in zip(('name', 'description', 'goal'), normalized,
                                       (120, 16000, 16000)):
            if not value or len(value) > limit:
                raise ValueError(f'template {field} must contain 1 to {limit} characters')
        return normalized

    @staticmethod
    def _check_template_name(db, name, *, exclude_id=None):
        key = name.casefold()
        if any(' '.join(row['name'].split()).casefold() == key for row in db.execute(
                'SELECT id,name FROM templates WHERE id<>?', (exclude_id or -1,))):
            raise ValueError('template name already exists')

    def get_template(self, template_id):
        if type(template_id) is not int or template_id < 1:
            raise ValueError('template ID must be positive')
        with self._connect(write=False) as db:
            row = db.execute('SELECT * FROM templates WHERE id=?', (template_id,)).fetchone()
            if row is None:
                raise ValueError('unknown template')
            return dict(row)

    def list_templates(self):
        with self._connect(write=False) as db:
            return [dict(row) for row in db.execute(
                'SELECT * FROM templates ORDER BY updated_at DESC,id DESC')]

    def update_template(self, template_id, *, name=None, description=None, goal=None):
        if type(template_id) is not int or template_id < 1:
            raise ValueError('template ID must be positive')
        if all(item is None for item in (name, description, goal)):
            raise ValueError('template update requires at least one field')
        with self._connect() as db:
            row = db.execute('SELECT * FROM templates WHERE id=?', (template_id,)).fetchone()
            if row is None:
                raise ValueError('unknown template')
            fields = self._template_fields(
                row['name'] if name is None else name,
                row['description'] if description is None else description,
                row['goal'] if goal is None else goal,
            )
            self._check_template_name(db, fields[0], exclude_id=template_id)
            db.execute("UPDATE templates SET name=?,description=?,goal=?,"
                       "updated_at=strftime('%Y-%m-%d %H:%M:%f','now') "
                       'WHERE id=?', (*fields, template_id))
        return self.get_template(template_id)

    def delete_template(self, template_id):
        if type(template_id) is not int or template_id < 1:
            raise ValueError('template ID must be positive')
        with self._connect() as db:
            changed = db.execute('DELETE FROM templates WHERE id=?', (template_id,)).rowcount
            if not changed:
                raise ValueError('unknown template')

    def create_from_template(self, template_id, *, source_task_ids=(), timeout_seconds=0):
        with self._connect() as db:
            template = db.execute('SELECT description,goal FROM templates WHERE id=?', (template_id,)).fetchone()
            if template is None:
                raise ValueError('unknown template')
            return self._create(db, *template, source_task_ids, timeout_seconds)

    def create(self, description, goal='', *, source_task_ids=(), timeout_seconds=0):
        if not isinstance(goal, str):
            raise ValueError('expected a goal string')  # noqa: TRY004 - persisted API contract
        with self._connect() as db:
            return self._create(db, _text(description), goal, source_task_ids, timeout_seconds)

    def _create(self, db, description, goal, source_task_ids, timeout_seconds=0):
        if type(timeout_seconds) is not int or timeout_seconds < 0:
            raise ValueError('timeout_seconds must be a nonnegative integer')
        sources = tuple(source_task_ids)
        if len(sources) > _MAX_SOURCE_TASKS:
            raise ValueError('at most eight direct source tasks are allowed')
        if any(type(s) is not int or not 0 < s < 2**63 for s in sources):
            raise ValueError('expected positive source task IDs')
        if len(set(sources)) != len(sources):
            raise ValueError('duplicate source task')
        exploration = db.execute('INSERT INTO explorations DEFAULT VALUES').lastrowid
        self._node(db, exploration, 'fact', 'origin', description, 'system')
        task_id = db.execute('INSERT INTO tasks(exploration_id,description,goal,timeout_seconds) '
                             'VALUES(?,?,?,?)',
                             (exploration, description, goal, timeout_seconds)).lastrowid
        for source in sources:
            if source == task_id or not db.execute('SELECT 1 FROM tasks WHERE id=?', (source,)).fetchone():
                raise ValueError('source must be a different existing task')
            db.execute('INSERT INTO task_relations VALUES(?,?)', (task_id, source))
        return task_id

    def admit(self, task_id, *, ready, at_capacity=False, ready_backlog=False, limit_enabled=True):
        """Persist bootstrap admission independently from public task status."""
        with self._connect() as db:
            task = self._task(db, task_id)
            if task['status'] != 'created' or task['bootstrapped']:
                raise ValueError('task admission is for initial bootstrap only')
            queued = limit_enabled and (not ready or at_capacity or ready_backlog)
            db.execute('UPDATE tasks SET queued=?, queue_mode=?, admitted=? WHERE id=?',
                       (queued, 'bootstrap' if queued else '', not queued, task_id))
            return 'queued' if queued else 'admitted'

    def configure_timeout(self, task_id, seconds):
        """Set the task's wall-clock budget before its first real Planner/Worker run."""
        if type(seconds) is not int or seconds < 0:
            raise ValueError('timeout_seconds must be a nonnegative integer')
        with self._connect() as db:
            task = self._task(db, task_id)
            if task['first_run_at'] is not None or task['status'] in _TERMINAL:
                raise ValueError('task timeout cannot change after first run')
            db.execute('UPDATE tasks SET timeout_seconds=? WHERE id=?', (seconds, task_id))

    def stamp_first_run(self, task_id, *, now=None):
        """Persist one absolute deadline; retries and process restarts reuse it."""
        at = time.time() if now is None else float(now)
        with self._connect() as db:
            task = self._task(db, task_id)
            if (not task['bootstrapped'] or not task['admitted'] or task['queued']
                    or task['status'] in (*_TERMINAL, 'paused')):
                raise ValueError('task is not ready for a real run')
            if task['first_run_at'] is not None:
                return task['deadline_at']
            deadline = at + task['timeout_seconds'] if task['timeout_seconds'] else None
            db.execute('UPDATE tasks SET first_run_at=?,deadline_at=? WHERE id=?',
                       (at, deadline, task_id))
            return deadline

    def begin_timeout_settlement(self, task_id, *, now=None):
        """Claim final settlement once after the stored deadline has passed."""
        at = time.time() if now is None else float(now)
        with self._connect() as db:
            task = self._task(db, task_id)
            if (task['status'] in _TERMINAL
                    or task['deadline_at'] is None or at < task['deadline_at']):
                return False
            db.execute('UPDATE tasks SET settling=1 WHERE id=?', (task_id,))
            return True

    def apply_final_plan(self, task_id, *, proofs=()):
        """A deadline round may prove goals but cannot create new intents."""
        with self._connect() as db:
            task = self._task(db, task_id)
            if not task['settling'] or task['status'] in _TERMINAL:
                raise ValueError('task is not settling')
            for goal_id, evidence_id in proofs:
                self._mark_goal_met(db, task_id, goal_id, evidence_id)
            db.execute('UPDATE tasks SET planner_revision=worker_revision WHERE id=?',
                       (task_id,))
            return not self._has(db, task['exploration_id'], "kind='goal' AND state='open'")

    def expire_running(self, task_id):
        """After the drain grace, settle in-flight intents before final judgment."""
        with self._connect() as db:
            task = self._task(db, task_id)
            if not task['settling'] or task['status'] in _TERMINAL:
                return 0
            db.execute("""
                UPDATE action_attempts SET status='cancelled', status_code=NULL
                WHERE task_id=? AND (status='reserved' OR (
                    status IN ('filtered','filter_bypassed') AND intent_id IN (
                        SELECT id FROM nodes WHERE exploration_id=? AND kind='intent' AND state='running'
                    )
                ))
            """, (task_id, task['exploration_id']))
            for row in db.execute("SELECT id FROM nodes WHERE exploration_id=? AND kind='intent' "
                                  "AND state='running'", (task['exploration_id'],)).fetchall():
                ledger.release_leases(db, task_id, row[0], settled=True)   # the doubtful actions were just cancelled
            count = db.execute("UPDATE nodes SET state='exhausted',completed_at=CURRENT_TIMESTAMP "
                               "WHERE exploration_id=? AND kind='intent' AND state='running'",
                               (task['exploration_id'],)).rowcount
            if count:
                db.execute('UPDATE tasks SET worker_revision=worker_revision+? WHERE id=?',
                           (count, task_id))
            return count

    def bootstrap(self, task_id, *, goals, constraints=(), objectives=None):
        """Store supplied decomposition output; no model invocation.

        Each goal becomes an objective. `objectives` optionally gives, per goal and in the same order,
        {"coverage": [...], "asset_scope": [...], "completion_conditions": [...]}.
        """
        decomposed = []
        for goal in goals:
            if not isinstance(goal, str):
                raise ValueError('expected a decomposed goal string')  # noqa: TRY004 - persisted API contract
            if goal.strip():
                decomposed.append(goal.strip())
        with self._connect() as db:
            task = self._task(db, task_id)
            if not task['admitted'] or task['bootstrapped'] or task['status'] != 'created':
                raise ValueError('bootstrap requires initial admission')
            exp = task['exploration_id']
            origin = self._origin(db, exp)
            fallback = task['goal'].strip()
            goal_origin = 'goals' if decomposed else 'system'
            if not decomposed and fallback:
                decomposed.append(fallback)
            specs = ledger.normalize_objective_specs(decomposed, objectives)
            goal_nodes = []
            for goal in decomposed:
                goal_id = self._node(db, exp, 'goal', 'open', goal, goal_origin)
                db.execute('INSERT INTO edges VALUES(?,?,?)', (origin, 'spawns', goal_id))
                goal_nodes.append((goal_id, goal))
            ledger.create_objectives(db, task_id, goal_nodes, specs)
            for kind, text in constraints:
                if kind not in ('allow', 'deny'):
                    raise ValueError('unknown constraint kind')
                db.execute('INSERT INTO constraints(exploration_id,kind,text,origin) VALUES(?,?,?,?)',
                           (exp, kind, _text(text), 'goals'))
            db.execute('UPDATE tasks SET bootstrapped=1 WHERE id=?', (task_id,))

    def _constraint_exploration(self, db, task_id):
        """Resolve live task constraints without changing persisted intent state.

        ARTEX constraint CRUD takes effect when the next Planner/Worker round
        reads the database. Existing intents keep their lifecycle state; concrete
        scope is still rechecked at the external-action boundary.
        """
        return self._task(db, task_id)['exploration_id']

    def add_constraint(self, task_id, kind, text):
        if kind not in ('allow', 'deny'):
            raise ValueError('constraint kind must be allow or deny')
        with self._connect() as db:
            exp = self._constraint_exploration(db, task_id)
            result = db.execute('INSERT INTO constraints(exploration_id,kind,text,origin) '
                                'VALUES(?,?,?,?)', (exp, kind, _text(text), 'human'))
            return result.lastrowid

    def update_constraint(self, task_id, constraint_id, kind, text):
        if kind not in ('allow', 'deny'):
            raise ValueError('constraint kind must be allow or deny')
        with self._connect() as db:
            exp = self._constraint_exploration(db, task_id)
            changed = db.execute("UPDATE constraints SET kind=?,text=? WHERE id=? "
                                 "AND exploration_id=? AND origin<>'diagnostic-bootstrap'",
                                 (kind, _text(text), constraint_id, exp)).rowcount
            if not changed:
                raise ValueError('constraint not found or not editable')

    def delete_constraint(self, task_id, constraint_id):
        with self._connect() as db:
            exp = self._constraint_exploration(db, task_id)
            changed = db.execute("DELETE FROM constraints WHERE id=? AND exploration_id=? "
                                 "AND origin<>'diagnostic-bootstrap'",
                                 (constraint_id, exp)).rowcount
            if not changed:
                raise ValueError('constraint not found or not editable')

    def add_intent(self, task_id, summary, *, priority=0, parent_id=None,
                   intent_id=None, depends_on=(), asset_scope=(), methodology_id=None,
                   methodology_version=None, completion_conditions=(), required_evidence=(),
                   roe_snapshot=None, resource_constraints=(), plan_version='1'):
        if type(priority) is not int:
            raise ValueError('intent priority must be an integer')
        request = type('IntentContract', (), {
            'intent_id': intent_id, 'depends_on': tuple(depends_on),
            'asset_scope': tuple(asset_scope), 'methodology_id': methodology_id,
            'methodology_version': methodology_version,
            'completion_conditions': tuple(completion_conditions),
            'required_evidence': tuple(required_evidence), 'roe_snapshot': roe_snapshot,
            'resource_constraints': tuple(resource_constraints), 'plan_version': plan_version,
        })()
        with self._connect() as db:
            task = self._task(db, task_id)
            if not task['bootstrapped'] or task['status'] in _TERMINAL or task['settling']:
                raise ValueError('task is not open for an intent')
            exp = task['exploration_id']
            if parent_id is None:
                parent_id = self._origin(db, exp)
            elif not db.execute('SELECT 1 FROM nodes WHERE id=? AND exploration_id=?',
                                (parent_id, exp)).fetchone():
                raise ValueError('intent parent must belong to this task')
            intent = self._node(db, exp, 'intent', 'open', _text(summary), 'planner', priority)
            db.execute('INSERT INTO edges VALUES(?,?,?)', (parent_id, 'derived_from', intent))
            payload = ledger.resolve_objective(db, exp, self._contract_payload(request))
            payload['intent_id'] = payload['intent_id'] or f'intent-{task_id}-{intent}'
            if db.execute('SELECT 1 FROM intent_contracts c JOIN nodes n ON n.id=c.node_id '
                          'WHERE c.intent_id=? AND n.exploration_id=?',
                          (payload['intent_id'], exp)).fetchone():
                raise ValueError('duplicate intent_id')
            self._insert_contract(db, intent, payload)
            for dependency in payload['depends_on']:
                dep_id = dependency if type(dependency) is int else self._intent_node_id(db, exp, dependency)
                if dep_id is None or not db.execute(
                        "SELECT 1 FROM nodes WHERE id=? AND exploration_id=? AND kind='intent'",
                        (dep_id, exp)).fetchone():
                    raise ValueError('intent dependency does not belong to this task')
                if dep_id == intent:
                    raise ValueError('intent cannot depend on itself')
                db.execute('INSERT INTO edges VALUES(?,?,?)', (dep_id, 'depends_on', intent))
            return intent

    SCOPE_REFUSAL_REASON = 'policy_restricted:out_of_operator_scope'
    CAPABILITY_REFUSAL_REASON = 'capability_unsupported:not_offered_by_this_product'

    def record_scope_refusal(self, task_id, summary, *, asset_scope=()):
        return self.record_refused_proposal(task_id, summary, self.SCOPE_REFUSAL_REASON, asset_scope=asset_scope)

    def record_capability_refusal(self, task_id, summary, *, asset_scope=()):
        """A proposal for something this product does not offer (a write method, an unregistered tool). Kept like a scope
        refusal, but reported as a product limit, never as a policy decision."""
        return self.record_refused_proposal(task_id, summary, self.CAPABILITY_REFUSAL_REASON, asset_scope=asset_scope)

    def record_refused_proposal(self, task_id, summary, reason, *, asset_scope=()):
        """Keep a Planner proposal that was refused as outside the operator-approved scope.

        It is stored as a blocked intent (never queued, never executed, no revision bump, so it triggers no re-plan). That
        reuses the Objective Ledger and the existing policy accounting: the goal it would have served is reported as limited by
        the operator's scope, and the model sees the refusal in its intents on every later turn instead of only the next one.
        Returns False when the same read was already recorded or the task no longer accepts intents."""
        text = _text(summary)
        request = type('IntentContract', (), {
            'intent_id': None, 'depends_on': (), 'asset_scope': tuple(asset_scope), 'methodology_id': None,
            'methodology_version': None, 'completion_conditions': (), 'required_evidence': (),
            'roe_snapshot': None, 'resource_constraints': (), 'plan_version': '1',
        })()
        with self._connect() as db:
            task = self._task(db, task_id)
            if not task['bootstrapped'] or task['status'] in _TERMINAL or task['settling']:
                return False
            exp = task['exploration_id']
            if db.execute("SELECT 1 FROM nodes WHERE exploration_id=? AND kind='intent' AND text=? AND state='blocked' "
                          "AND status_reason=?", (exp, text, reason)).fetchone():
                return False
            intent = self._node(db, exp, 'intent', 'blocked', text, 'planner', 0)
            db.execute('UPDATE nodes SET status_reason=?,completed_at=CURRENT_TIMESTAMP WHERE id=?',
                       (reason, intent))
            db.execute('INSERT INTO edges VALUES(?,?,?)', (self._origin(db, exp), 'derived_from', intent))
            payload = ledger.resolve_objective(db, exp, self._contract_payload(request))
            payload['intent_id'] = payload['intent_id'] or f'intent-{task_id}-{intent}'
            self._insert_contract(db, intent, payload)
            return True

    @staticmethod
    def _intent_node_id(db, exploration, intent_id):
        row = db.execute(
            'SELECT c.node_id FROM intent_contracts c JOIN nodes n ON n.id=c.node_id '
            'WHERE c.intent_id=? AND n.exploration_id=? AND n.kind=\'intent\'',
            (intent_id, exploration),
        ).fetchone()
        return row[0] if row else None

    def frontier(self, task_id, *, limit=20):
        """ARTEX Frontier: open intents, priority descending, ID ascending."""
        if type(limit) is not int or limit < 1:
            raise ValueError('frontier limit must be positive')
        with self._connect(write=False) as db:
            exp = self._task(db, task_id)['exploration_id']
            return [dict(row) for row in db.execute(
                "SELECT * FROM nodes WHERE exploration_id=? AND kind='intent' AND state='open' "
                'ORDER BY priority DESC,id ASC LIMIT ?', (exp, limit))]

    def claim_next(self, task_id, owner, *, eligible=None, weights=None):
        """Select and claim one intent in a single write transaction.

        Hard constraints come first and are never scored: dependencies, shared-resource leases and the
        caller's ROE eligibility check. The remaining candidates are ranked by `score_intent`; the chosen
        intent, its score components and the reasons others were skipped are stored in
        `scheduling_decisions`. The intent and its resource leases are taken in this one transaction.
        """
        owner = _text(owner)
        with self._connect() as db:
            task = self._task(db, task_id)
            if (not task['bootstrapped'] or task['queued'] or task['settling']
                    or self._goals_proved(db, task['exploration_id'])
                    or task['status'] in (*_TERMINAL, 'paused')
                    or task['deadline_at'] is not None and time.time() >= task['deadline_at']):
                return None
            exp = task['exploration_id']
            rows = db.execute("SELECT * FROM nodes WHERE exploration_id=? AND kind='intent' "
                              "AND state='open' ORDER BY priority DESC,id ASC", (exp,)).fetchall()
            skipped, candidates = [], []
            for row in rows:
                blocked = db.execute(
                    "SELECT dependency.state FROM edges e JOIN nodes dependency ON dependency.id=e.source "
                    "WHERE e.relation='depends_on' AND e.target=? "
                    "AND dependency.state NOT IN ('done','handed_off') ORDER BY dependency.id LIMIT 1",
                    (row['id'],),
                ).fetchone()
                if blocked is not None:
                    reason = ("dependency_failed" if blocked[0] in ('blocked', 'stopped', 'exhausted')
                              else "dependency_not_completed")
                    db.execute("UPDATE nodes SET status_reason=? WHERE id=? AND state='open'", (reason, row['id']))
                    skipped.append({'node_id': row['id'], 'reason': reason})
                    continue
                contract = db.execute('SELECT * FROM intent_contracts WHERE node_id=?', (row['id'],)).fetchone()
                view = self._contract_view(contract) if contract is not None else {}
                intent = {**dict(row), **view}
                if eligible is not None:
                    refusal = eligible(intent)
                    if refusal:
                        db.execute("UPDATE nodes SET state='blocked',status_reason=?,completed_at=CURRENT_TIMESTAMP "
                                   "WHERE id=? AND state='open'", (f'roe_blocked:{refusal}', row['id']))
                        db.execute('UPDATE tasks SET worker_revision=worker_revision+1 WHERE id=?', (task_id,))
                        skipped.append({'node_id': row['id'], 'reason': f'roe_blocked:{refusal}'})
                        continue
                conflict = ledger.lease_conflict(db, task_id, view.get('resource_constraints') or (), row['id'])
                if conflict is not None:
                    reason = f'resource_conflict:{conflict[0]}:{conflict[1]}'
                    db.execute("UPDATE nodes SET status_reason=? WHERE id=? AND state='open'", (reason, row['id']))
                    skipped.append({'node_id': row['id'], 'reason': reason})
                    continue
                candidates.append(intent)
            objectives = ledger.scheduling_index(db, exp)
            seen, failed = set(), {}
            for other in db.execute("SELECT text,state FROM nodes WHERE exploration_id=? AND kind='intent' "
                                    "AND state IN ('done','running','blocked','exhausted','stopped')", (exp,)):
                signature = semantic_action_signature(other['text'])
                if signature is None:
                    continue
                if other['state'] in ('done', 'running'):
                    seen.add(signature)
                else:
                    failed[signature] = failed.get(signature, 0) + 1
            filtered_candidates = []
            for intent in candidates:
                semantic_signature = semantic_action_signature(intent.get('text'))
                if semantic_signature is not None and failed.get(semantic_signature, 0) >= MAX_SEMANTIC_FAILURES:
                    reason = 'semantic_retry_exhausted'
                    db.execute("UPDATE nodes SET status_reason=? WHERE id=? AND state='open'",
                               (reason, intent['id']))
                    skipped.append({'node_id': intent['id'], 'reason': reason,
                                    'vulnerability_class': vulnerability_class(intent.get('text'))})
                    continue
                filtered_candidates.append(intent)
            candidates = filtered_candidates
            if not candidates:
                return None
            scored = sorted(((score_intent(item, objectives=objectives, seen_signatures=seen,
                                           failed_attempts=failed, weights=weights), item)
                             for item in candidates), key=lambda pair: (-pair[0].total, pair[1]['id']))
            claimed_resources = set()
            for score, intent in scored:
                resources = tuple(intent.get('resource_constraints') or ())
                if claimed_resources.intersection(resources):
                    continue
                changed = db.execute("UPDATE nodes SET state='running',owner=?,status_reason=NULL "
                                     "WHERE id=? AND state='open'", (owner, intent['id'])).rowcount
                if not changed:
                    continue
                ledger.acquire_leases(db, task_id, resources, intent['id'], owner)
                db.execute('INSERT INTO scheduling_decisions(task_id,node_id,owner,score,detail) VALUES(?,?,?,?,?)',
                           (task_id, intent['id'], owner, score.total, json.dumps({
                               'intent_id': intent.get('intent_id'), 'score': score.to_dict(),
                               'considered': [{'node_id': other['id'], 'total': round(other_score.total, 4)}
                                              for other_score, other in scored],
                               'skipped': skipped, 'leases': list(resources)}, ensure_ascii=False)))
                claimed = dict(db.execute('SELECT * FROM nodes WHERE id=?', (intent['id'],)).fetchone())
                claimed['pause_generation'] = task['pause_generation']
                contract = db.execute('SELECT * FROM intent_contracts WHERE node_id=?', (intent['id'],)).fetchone()
                if contract is not None:
                    claimed.update(self._contract_view(contract))
                    claimed['depends_on'] = [dependency['intent_id'] for dependency in db.execute(
                        "SELECT c.intent_id FROM edges e JOIN intent_contracts c ON c.node_id=e.source "
                        "WHERE e.relation='depends_on' AND e.target=? ORDER BY c.intent_id",
                        (intent['id'],),
                    )]
                claimed['schedule'] = {'score': round(score.total, 4), 'rationale': score.rationale}
                return claimed
            return None

    def recover_running(self, task_id):
        """Reopen work left running by a stopped coordinator, as ARTEX does on restart."""
        with self._connect() as db:
            exp = self._task(db, task_id)['exploration_id']
            running = [row[0] for row in db.execute(
                "SELECT id FROM nodes WHERE exploration_id=? AND kind='intent' AND state='running'", (exp,))]
            for node_id in running:
                # A reserved action may have reached the target before the crash: keep its leases as 'unknown'.
                ledger.release_leases(db, task_id, node_id)
            return db.execute("UPDATE nodes SET state='open',owner=NULL,status_reason=NULL,completed_at=NULL "
                              "WHERE exploration_id=? AND kind='intent' AND state='running'",
                              (exp,)).rowcount

    def recover_http_observation(self, task_id, expected_intent):
        """Recover one status check without repeating a possibly sent HTTP request."""
        with self._connect() as db:
            task = self._task(db, task_id)
            intents = db.execute("SELECT id,state,text FROM nodes WHERE exploration_id=? "
                                 "AND kind='intent'", (task['exploration_id'],)).fetchall()
            if len(intents) > 1 or any(intent['text'] != expected_intent for intent in intents):
                raise ValueError('checkpoint contains work outside the single HTTP observation')
            if not intents or intents[0]['state'] != 'running':
                return
            intent_id = intents[0]['id']
            attempted = db.execute('SELECT 1 FROM action_attempts WHERE task_id=? AND intent_id=?',
                                   (task_id, intent_id)).fetchone()
            if attempted:
                db.execute("UPDATE action_attempts SET status='cancelled' "
                           "WHERE task_id=? AND intent_id=? AND status='reserved'", (task_id, intent_id))
                db.execute("UPDATE nodes SET state='stopped',status_reason='recovered_after_http_checkpoint',completed_at=CURRENT_TIMESTAMP WHERE id=?",
                           (intent_id,))
                db.execute('UPDATE tasks SET worker_revision=worker_revision+1 WHERE id=?', (task_id,))
            else:
                db.execute("UPDATE nodes SET state='open',owner=NULL,status_reason=NULL,completed_at=NULL WHERE id=?",
                           (intent_id,))

    def reopen_intent(self, task_id, intent_id):
        """ARTEX rerun control: never reopen an already completed intent."""
        with self._connect() as db:
            exp = self._task(db, task_id)['exploration_id']
            return bool(db.execute("UPDATE nodes SET state='open',owner=NULL,status_reason=NULL,completed_at=NULL "
                                   "WHERE id=? AND exploration_id=? AND kind='intent' "
                                   "AND state IN ('blocked','exhausted','stopped')",
                                   (intent_id, exp)).rowcount)

    def stop_running_intent(self, task_id, intent_id):
        """Stop one claimed intent without stopping the task or sibling Workers."""
        with self._connect() as db:
            task = self._task(db, task_id)
            if (task['status'] in _TERMINAL or task['settling']
                    or task['deadline_at'] is not None and time.time() >= task['deadline_at']):
                return False
            changed = bool(db.execute(
                "UPDATE nodes SET state='stopped',completed_at=CURRENT_TIMESTAMP "
                "WHERE id=? AND exploration_id=? AND kind='intent' AND state='running'",
                (intent_id, task['exploration_id']),
            ).rowcount)
            if changed:
                ledger.release_leases(db, task_id, intent_id)
                db.execute('UPDATE tasks SET worker_revision=worker_revision+1 WHERE id=?',
                           (task_id,))
            return changed

    def save_verification_feedback(self, task_id, intent_node_id, feedback):
        """Keep what a refusal told the Strategy Agent, so a pause, stop, resume or restart does not lose it."""
        with self._connect() as db:
            self._task(db, task_id)
            db.execute('INSERT INTO verification_reports(node_id,feedback) VALUES(?,?) '
                       'ON CONFLICT(node_id) DO UPDATE SET feedback=excluded.feedback, updated_at=CURRENT_TIMESTAMP',
                       (intent_node_id, json.dumps(feedback, ensure_ascii=False)))

    def get_semantic_verdict(self, task_id, intent_node_id, basis):
        with self._connect(write=False) as db:
            self._task(db, task_id)
            row = db.execute('SELECT semantic FROM verification_reports WHERE node_id=? AND basis=? '
                             'AND semantic IS NOT NULL', (intent_node_id, basis)).fetchone()
            return json.loads(row[0]) if row else None

    def put_semantic_verdict(self, task_id, intent_node_id, basis, semantic):
        with self._connect() as db:
            self._task(db, task_id)
            db.execute('INSERT INTO verification_reports(node_id,basis,semantic) VALUES(?,?,?) '
                       'ON CONFLICT(node_id) DO UPDATE SET basis=excluded.basis, semantic=excluded.semantic, '
                       'updated_at=CURRENT_TIMESTAMP',
                       (intent_node_id, basis, json.dumps(semantic, ensure_ascii=False)))

    def release_unknown_resources(self, task_id, *, resource=None, reason):
        """Operator decision: release leases held in doubt after a Worker ended with an action unfinished."""
        _text(reason)
        with self._connect() as db:
            self._task(db, task_id)
            query = "DELETE FROM resource_leases WHERE task_id=? AND state='unknown'"
            args = [task_id]
            if resource is not None:
                query += ' AND resource=?'
                args.append(resource)
            return db.execute(query, args).rowcount

    def abandon_goal(self, task_id, goal_id):
        with self._connect() as db:
            task = self._task(db, task_id)
            if task['status'] in _TERMINAL:
                return False
            return bool(db.execute("UPDATE nodes SET state='abandoned',completed_at=CURRENT_TIMESTAMP "
                                   "WHERE id=? AND exploration_id=? AND kind='goal' AND state='open'",
                                   (goal_id, task['exploration_id'])).rowcount)

    def pause(self, task_id):
        with self._connect() as db:
            self._task(db, task_id)
            return bool(db.execute("UPDATE tasks SET status='paused',pause_generation=pause_generation+1 "
                                   "WHERE id=? AND status='created'",
                                   (task_id,)).rowcount)

    def resume(self, task_id):
        with self._connect() as db:
            self._task(db, task_id)
            return bool(db.execute("UPDATE tasks SET status='created' WHERE id=? AND status='paused'",
                                   (task_id,)).rowcount)

    # ---- operator steering ------------------------------------------------------------------------------------------
    def add_instruction(self, task_id, text, *, source='operator'):
        """Record what the operator said. Only a task that can still act on it queues it; the rest is recorded as rejected."""
        text = _text(text).strip()
        if not text or len(text) > 4000:
            raise ValueError('instruction must be 1-4000 characters')
        if source != 'operator':
            raise ValueError('only the operator can steer a task')
        with self._connect() as db:
            task = self._task(db, task_id)
            state, reason = 'queued', None
            if task['status'] in _TERMINAL:
                state, reason = 'rejected', 'run_not_active'
            return db.execute('INSERT INTO operator_instructions(task_id,text,state,reason,source,finished_at) VALUES(?,?,?,?,?,?)',
                              (task_id, text, state, reason, source,
                               None if state == 'queued' else time.strftime('%Y-%m-%d %H:%M:%S'))).lastrowid

    def queued_instruction_count(self, task_id):
        with self._connect(write=False) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operator_instructions'").fetchone():
                return 0
            return db.execute("SELECT COUNT(*) FROM operator_instructions WHERE task_id=? AND state='queued'",
                              (task_id,)).fetchone()[0]

    def claim_instructions(self, task_id):
        """Hand every queued instruction to Strategy at once, at a safe boundary (between two Planner calls).

        Work that has not started (open intents) is set aside so the new direction is planned against it, not behind it;
        Strategy sees what was set aside and re-proposes whatever is still wanted. Running work is never touched."""
        with self._connect() as db:
            task = self._task(db, task_id)
            if task['status'] in _TERMINAL or task['status'] == 'paused':
                return [], []
            rows = db.execute("SELECT id,text FROM operator_instructions WHERE task_id=? AND state='queued' ORDER BY id",
                              (task_id,)).fetchall()
            if not rows:
                return [], []
            open_rows = db.execute(
                "SELECT n.id,n.text,k.intent_id FROM nodes n LEFT JOIN intent_contracts k ON k.node_id=n.id "
                "WHERE n.exploration_id=? AND n.kind='intent' AND n.state='open' ORDER BY n.id",
                (task['exploration_id'],)).fetchall()
            for row in open_rows:
                db.execute("UPDATE nodes SET state='stopped',status_reason='superseded_by_steer',"
                           "completed_at=CURRENT_TIMESTAMP WHERE id=?", (row['id'],))
            set_aside = [{'id': r['id'], 'intent_id': r['intent_id'], 'summary': r['text']} for r in open_rows]
            ids = [r['id'] for r in rows]
            db.execute("UPDATE operator_instructions SET state='processing',processing_at=CURRENT_TIMESTAMP,"
                       "superseded_intent_ids=? WHERE id IN (%s)" % ','.join('?' * len(ids)),
                       (json.dumps([r['id'] for r in open_rows]), *ids))
            if open_rows:
                db.execute('UPDATE tasks SET worker_revision=worker_revision+1 WHERE id=?', (task_id,))
            return [{'id': r['id'], 'text': r['text']} for r in rows], set_aside

    def requeue_instructions(self, ids):
        """Planning was interrupted (a pause, a stop) before the plan was committed: the instruction waits again."""
        ids = list(ids)
        if ids:
            with self._connect() as db:
                db.execute("UPDATE operator_instructions SET state='queued',processing_at=NULL WHERE state='processing' "
                           "AND id IN (%s)" % ','.join('?' * len(ids)), ids)

    def finish_instructions(self, ids, state, reason=None, intent_ids=()):
        if state not in ('applied', 'rejected', 'failed'):
            raise ValueError('unknown instruction outcome')
        ids = list(ids)
        if not ids:
            return
        with self._connect() as db:
            db.execute("UPDATE operator_instructions SET state=?,reason=?,intent_ids=?,finished_at=CURRENT_TIMESTAMP "
                       "WHERE state='processing' AND id IN (%s)" % ','.join('?' * len(ids)),
                       (state, reason, json.dumps(list(intent_ids)), *ids))

    def has_action_attempt(self, task_id, action_key):
        with self._connect(write=False) as db:
            self._task(db, task_id)
            return db.execute('SELECT 1 FROM action_attempts WHERE task_id=? AND action_key=?',
                              (task_id, _text(action_key))).fetchone() is not None

    def action_still_active(self, task_id, intent_id, owner, action_key):
        """Check a reserved action after external I/O, before releasing its response."""
        with self._connect(write=False) as db:
            task = self._task(db, task_id)
            if (task['status'] in (*_TERMINAL, 'paused') or task['settling']
                    or self._goals_proved(db, task['exploration_id'])
                    or task['deadline_at'] is not None and time.time() >= task['deadline_at']):
                return False
            return db.execute(
                "SELECT 1 FROM action_attempts a JOIN nodes n ON n.id=a.intent_id "
                "WHERE a.task_id=? AND a.intent_id=? AND a.owner=? AND a.action_key=? "
                "AND a.status IN ('reserved','filtered','filter_bypassed') "
                "AND a.pause_generation=? "
                "AND n.state='running' AND n.owner=?",
                (task_id, intent_id, owner, action_key, task['pause_generation'], owner),
            ).fetchone() is not None

    def approvals_waiting(self, task_id):
        """How many actions of this task wait for a decision (a person's, or the AI judge's). Nothing new can be learned from
        them until they are decided."""
        with self._connect(write=False) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='intercept_pending'").fetchone():
                return 0
            return db.execute("SELECT COUNT(*) FROM intercept_pending WHERE task_id=? AND state='pending'",
                              (task_id,)).fetchone()[0]

    def worker_still_active(self, task_id, intent_id, owner, *, expected_pause_generation=None):
        """Prevent a late filtered response becoming a Worker observation."""
        with self._connect(write=False) as db:
            task = self._task(db, task_id)
            if (task['status'] in (*_TERMINAL, 'paused') or task['settling']
                    or self._goals_proved(db, task['exploration_id'])
                    or task['deadline_at'] is not None and time.time() >= task['deadline_at']):
                return False
            if (expected_pause_generation is not None
                    and task['pause_generation'] != expected_pause_generation):
                return False
            return db.execute(
                "SELECT 1 FROM nodes WHERE id=? AND exploration_id=? AND kind='intent' "
                "AND state='running' AND owner=?",
                (intent_id, task['exploration_id'], owner),
            ).fetchone() is not None

    def reserve_action(self, task_id, intent_id, owner, action_key, *, expected_pause_generation=None):
        """Reserve before the external effect so a restart cannot silently replay it."""
        with self._connect() as db:
            task = self._task(db, task_id)
            if (task['status'] in (*_TERMINAL, 'paused') or not task['bootstrapped']
                    or self._goals_proved(db, task['exploration_id'])
                    or task['settling'] or task['deadline_at'] is not None
                    and time.time() >= task['deadline_at']):
                return False
            if (expected_pause_generation is not None
                    and task['pause_generation'] != expected_pause_generation):
                return False
            if not db.execute("SELECT 1 FROM nodes WHERE id=? AND exploration_id=? "
                              "AND kind='intent' AND state='running' AND owner=?",
                              (intent_id, task['exploration_id'], _text(owner))).fetchone():
                return False
            return bool(db.execute('INSERT OR IGNORE INTO action_attempts'
                                   '(task_id,action_key,intent_id,owner,pause_generation) '
                                   'VALUES(?,?,?,?,?)',
                                   (task_id, _text(action_key), intent_id, owner,
                                    task['pause_generation'])).rowcount)

    def finish_action(self, task_id, action_key, *, status, status_code=None):
        if status not in (
            'filtered', 'filter_bypassed', 'filter_failed', 'filter_timeout', 'filter_uncertain',
            'filter_model_unavailable', 'filter_invalid_model_response',
            'filter_input_rejected', 'filter_unsupported_content',
            'filter_internal_error', 'filter_capture_failed',
            'transport_failed', 'cancelled',
        ):
            raise ValueError('unknown action status')
        with self._connect() as db:
            prior = ("status IN ('reserved','filtered','filter_bypassed')"
                     if status == 'cancelled' else "status='reserved'")
            return bool(db.execute("UPDATE action_attempts SET status=?,status_code=? "
                                   f"WHERE task_id=? AND action_key=? AND {prior}",
                                   (status, status_code, task_id, _text(action_key))).rowcount)

    def claim_intent(self, task_id, intent_id, owner):
        with self._connect() as db:
            task = self._task(db, task_id)
            if (not task['bootstrapped'] or task['queued'] or task['settling']
                    or self._goals_proved(db, task['exploration_id'])
                    or task['status'] in (*_TERMINAL, 'paused')
                    or task['deadline_at'] is not None and time.time() >= task['deadline_at']):
                return False
            return bool(db.execute("UPDATE nodes SET state='running',owner=? WHERE id=? AND exploration_id=? "
                                   "AND kind='intent' AND state='open'",
                                   (_text(owner), intent_id, task['exploration_id'])).rowcount)

    def add_observation(self, task_id, intent_id, summary):
        return self._record_evidence(task_id, intent_id, 'fact', summary)

    def add_finding(self, task_id, intent_id, summary):
        """Record the local finding node used as proof; details belong to the finding store."""
        return self._record_evidence(task_id, intent_id, 'finding', summary)

    def _record_evidence(self, task_id, intent_id, kind, summary):
        with self._connect() as db:
            exp = self._task(db, task_id)['exploration_id']
            if not db.execute("SELECT 1 FROM nodes WHERE id=? AND exploration_id=? "
                              "AND kind='intent' AND state='running'", (intent_id, exp)).fetchone():
                raise ValueError('evidence requires a running local intent')
            evidence = self._node(db, exp, kind, 'confirmed', _text(summary), 'worker')
            db.execute('INSERT INTO edges VALUES(?,?,?)', (intent_id, 'yields', evidence))
            return evidence

    def finish_intent(self, task_id, intent_id, state):
        if state not in ('done', 'blocked', 'stopped', 'exhausted'):
            raise ValueError('unknown intent settlement')
        with self._connect() as db:
            exp = self._task(db, task_id)['exploration_id']
            changed = bool(db.execute("UPDATE nodes SET state=?,completed_at=CURRENT_TIMESTAMP "
                                      "WHERE id=? AND exploration_id=? AND kind='intent' AND state='running'",
                                      (state, intent_id, exp)).rowcount)
            if changed:
                ledger.release_leases(db, task_id, intent_id)
                db.execute('UPDATE tasks SET worker_revision=worker_revision+1 WHERE id=?', (task_id,))
            return changed

    def mark_goal_met(self, task_id, goal_id, evidence_id):
        with self._connect() as db:
            return self._mark_goal_met(db, task_id, goal_id, evidence_id)

    def _mark_goal_met(self, db, task_id, goal_id, evidence_id):
        exp = self._task(db, task_id)['exploration_id']
        if ledger.has_gaps(db, goal_id):
            # A goal with required coverage is not met by one intent's proof while items are uncovered.
            return False
        evidence = db.execute("""
            SELECT 1 FROM nodes n JOIN tasks t ON t.exploration_id=n.exploration_id
            WHERE n.id=? AND n.kind IN ('fact','finding')
              AND (t.id=? OR t.id IN (SELECT source_task_id FROM task_relations WHERE task_id=?))
        """, (evidence_id, task_id, task_id)).fetchone()
        if evidence is None:
            raise ValueError('expected a fact or finding from this task or a direct source task')
        if not db.execute("UPDATE nodes SET state='met' WHERE id=? AND exploration_id=? AND kind='goal'",
                          (goal_id, exp)).rowcount:
            raise ValueError('goal must belong to the current task')
        db.execute('INSERT OR IGNORE INTO edges VALUES(?,?,?)', (evidence_id, 'proves', goal_id))
        return not self._has(db, exp, "kind='goal' AND state='open'")

    @staticmethod
    def _record_planner_finding(db, task_id, exploration_id, finding):
        """Persist one prepared finding and all associations in this transaction."""
        try:
            intent_id = finding.source_intent_id
            fact_ids = tuple(finding.fact_ids)
            name = _text(finding.name)
            severity = finding.severity
            summary = _text(finding.summary)
            evidence = tuple(finding.evidence)
            endpoint_key = _text(finding.endpoint_key)
            cwe_id = getattr(finding, 'cwe_id', None)
            cvss_vector = getattr(finding, 'cvss_vector', None)
            cvss_rationale = getattr(finding, 'cvss_rationale', None)
        except (AttributeError, TypeError):
            raise ValueError('invalid prepared finding') from None
        if (type(intent_id) is not int or not fact_ids
                or any(type(fact_id) is not int for fact_id in fact_ids)
                or len(set(fact_ids)) != len(fact_ids)
                or severity not in ('critical', 'high', 'medium', 'low')
                or len(name) > 200 or len(summary) > 2000
                or not evidence or len({digest for digest, _ in evidence}) != len(evidence)):
            raise ValueError('invalid prepared finding')
        if not db.execute(
            "SELECT 1 FROM nodes WHERE id=? AND exploration_id=? "
            "AND kind='intent' AND state IN ('done','blocked')",   # blocked: a refused completion keeps its facts
            (intent_id, exploration_id),
        ).fetchone():
            raise ValueError('finding source must be a completed task intent')
        for fact_id in fact_ids:
            if not db.execute(
                "SELECT 1 FROM nodes n JOIN edges e ON e.target=n.id "
                "WHERE n.id=? AND n.exploration_id=? AND n.kind='fact' "
                "AND n.state='confirmed' AND e.source=? AND e.relation='yields'",
                (fact_id, exploration_id, intent_id),
            ).fetchone():
                raise ValueError('finding facts must be yielded by the cited intent')
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='traffic_captures'"
        ).fetchone():
            raise ValueError('finding requires captured HTTP traffic')
        for digest, role in evidence:
            if (not isinstance(digest, str) or len(digest) != 64
                    or any(char not in '0123456789abcdef' for char in digest)
                    or role not in ('baseline', 'proof', 'verification', 'supporting')):
                raise ValueError('invalid prepared finding evidence')
            if not db.execute(
                "SELECT 1 FROM evidence_objects eo JOIN traffic_captures tc "
                "ON tc.response_sha256=eo.sha256 WHERE eo.sha256=? "
                "AND tc.task_id=? AND tc.intent_id=?",
                (digest, task_id, intent_id),
            ).fetchone():
                raise ValueError('finding evidence must come from the cited traffic')

        db.execute("INSERT OR IGNORE INTO assets(kind,asset_key) VALUES('endpoint',?)",
                   (endpoint_key,))
        asset_id = db.execute(
            "SELECT id FROM assets WHERE kind='endpoint' AND asset_key=?", (endpoint_key,)
        ).fetchone()[0]

        proof_digests = tuple(dict.fromkeys(digest for digest, _ in evidence))
        existing = None
        if proof_digests:
            placeholders = ','.join('?' for _ in proof_digests)
            # A model may re-report the same weakness from a different intent
            # with a different title or CWE.  The response digest is the stable
            # identity of the observed proof, so collapse those repetitions at
            # persistence time while keeping distinct endpoint responses apart.
            existing = db.execute(
                "SELECT fr.id,fr.node_id,fr.name,fr.severity,fr.cwe_id,fr.cvss_vector "
                "FROM finding_records fr "
                "JOIN finding_assets fa ON fa.finding_id=fr.id "
                "JOIN assets a ON a.id=fa.asset_id AND a.kind='endpoint' "
                "JOIN finding_evidence fe ON fe.finding_id=fr.id "
                f"WHERE fr.task_id=? AND a.asset_key=? AND fe.sha256 IN ({placeholders}) "
                "ORDER BY fr.id LIMIT 1",
                (task_id, endpoint_key, *proof_digests),
            ).fetchone()
        if existing is None:
            node_id = db.execute(
                "INSERT INTO nodes(exploration_id,kind,state,text,origin,completed_at) "
                "VALUES(?, 'finding', 'confirmed', ?, 'planner', CURRENT_TIMESTAMP)",
                (exploration_id, f'{name}: {summary}'),
            ).lastrowid
            db.execute('INSERT INTO edges VALUES(?,?,?)', (intent_id, 'yields', node_id))
            finding_id = db.execute(
                "INSERT INTO finding_records(task_id,node_id,name,severity,status,summary,cwe_id,cvss_vector,cvss_rationale) "
                "VALUES(?,?,?,?, 'confirmed', ?, ?, ?, ?)",
                (task_id, node_id, name, severity, summary, cwe_id, cvss_vector, cvss_rationale),
            ).lastrowid
        else:
            finding_id, node_id = existing['id'], existing['node_id']
            current_rank = _SEVERITY_RANK.get(existing['severity'], 0)
            new_rank = _SEVERITY_RANK.get(severity, 0)
            prefer_new = new_rank > current_rank
            if (cwe_id and existing['cwe_id'] in (None, 'CWE-200')
                    and cwe_id != 'CWE-200'):
                prefer_new = True
            if prefer_new:
                db.execute(
                    'UPDATE finding_records SET name=?,severity=?,summary=?,cwe_id=? WHERE id=?',
                    (name, severity if new_rank >= current_rank else existing['severity'],
                     summary, cwe_id or existing['cwe_id'], finding_id),
                )
            elif cwe_id:
                db.execute('UPDATE finding_records SET cwe_id=? WHERE id=? AND cwe_id IS NULL',
                           (cwe_id, finding_id))
            # A re-report of the same proof may be the first to rate it: fill an empty vector, never overwrite one.
            if cvss_vector:
                db.execute('UPDATE finding_records SET cvss_vector=?,cvss_rationale=? WHERE id=? AND cvss_vector IS NULL',
                           (cvss_vector, cvss_rationale, finding_id))

        for fact_id in fact_ids:
            db.execute('INSERT OR IGNORE INTO edges VALUES(?,?,?)',
                       (fact_id, 'supports', node_id))
        next_position = db.execute(
            'SELECT COUNT(*) FROM finding_evidence WHERE finding_id=?', (finding_id,)
        ).fetchone()[0]
        added_evidence = False
        for digest, role in evidence:
            changed = bool(db.execute(
                'INSERT OR IGNORE INTO finding_evidence VALUES(?,?,?,?)',
                (finding_id, digest, role, next_position),
            ).rowcount)
            if changed:
                next_position += 1
                added_evidence = True
        if existing is not None and added_evidence:
            db.execute(
                'UPDATE finding_records SET evidence_version=evidence_version+1 WHERE id=?',
                (finding_id,),
            )
        db.execute(
            "INSERT OR IGNORE INTO task_asset_links "
            "(task_id,asset_id,source,source_summary,source_node_id) "
            "VALUES(?,?,'planner','Evidence-backed finding endpoint',?)",
            (task_id, asset_id, node_id),
        )
        db.execute('INSERT OR IGNORE INTO node_assets VALUES(?,?)', (node_id, asset_id))
        db.execute('INSERT OR IGNORE INTO finding_assets VALUES(?,?)', (finding_id, asset_id))
        return node_id

    def _insert_intents(self, db, task, requests, *, origin):
        """Admit intent requests: contract shape, objective link, duplicate ids, dependencies, cycles."""
        exp = task['exploration_id']
        task_id = task['id']
        created = []
        pending_contracts = []
        local_ids = {}
        for index, request in enumerate(requests, 1):
            if hasattr(request, 'summary'):
                summary = request.summary
                priority = request.priority
                parent_id = request.parent_id
                payload = ledger.resolve_objective(db, exp, self._contract_payload(request))
            else:
                try:
                    summary, priority, parent_id = request
                except (TypeError, ValueError):
                    raise ValueError('invalid intent request') from None
                payload = ledger.resolve_objective(
                    db, exp, self._contract_payload(type('IntentContract', (), {})()))
            if type(priority) is not int:
                raise ValueError('intent priority must be an integer')
            if parent_id is None:
                parent_id = self._origin(db, exp)
            elif not db.execute('SELECT 1 FROM nodes WHERE id=? AND exploration_id=?',
                                (parent_id, exp)).fetchone():
                raise ValueError('intent parent must belong to this task')
            node_id = self._node(db, exp, 'intent', 'open', _text(summary), origin, priority)
            # node_id (the DB's own auto-increment key) is unique on its own, unlike worker_revision: two planner
            # rounds can commit at the same worker_revision (e.g. back-to-back heartbeat replans while a worker is
            # still stuck), and index alone would then collide across those rounds.
            contract_id = payload['intent_id'] or f'intent-{task_id}-{node_id}'
            if contract_id in local_ids or self._intent_node_id(db, exp, contract_id) is not None:
                # A Planner restating a name it already used (typical when several workers re-plan in parallel and
                # the model repeats the id it saw) is new work under an old label, not a broken plan: keep the work
                # and give it the node's own unique id instead of failing the whole round.
                contract_id = f'intent-{task_id}-{node_id}'
            payload['intent_id'] = contract_id
            self._insert_contract(db, node_id, payload)
            db.execute('INSERT INTO edges VALUES(?,?,?)', (parent_id, 'derived_from', node_id))
            local_ids[contract_id] = node_id
            pending_contracts.append((node_id, payload))
            created.append(node_id)
        dependency_graph = {}
        for node_id, payload in pending_contracts:
            resolved = []
            for dependency in payload['depends_on']:
                dependency_node = dependency if type(dependency) is int else (
                    local_ids.get(dependency) or self._intent_node_id(db, exp, dependency)
                )
                if dependency_node is None or not db.execute(
                        "SELECT 1 FROM nodes WHERE id=? AND exploration_id=? AND kind='intent'",
                        (dependency_node, exp)).fetchone():
                    raise ValueError('intent dependency does not belong to this task')
                if dependency_node == node_id:
                    raise ValueError('intent cannot depend on itself')
                resolved.append(dependency_node)
            dependency_graph[node_id] = set(resolved)
        try:
            TopologicalSorter(dependency_graph).prepare()
        except CycleError:
            raise ValueError('cyclic intent dependencies') from None
        for node_id, dependencies in dependency_graph.items():
            for dependency_node in dependencies:
                db.execute('INSERT INTO edges VALUES(?,?,?)',
                           (dependency_node, 'depends_on', node_id))
        return created

    def add_verification_followups(self, task_id, source_intent_id, requests, *, limit=1):
        """Admit follow-up intents a Verification Agent asked for, through the same admission as a plan.

        At most `limit` follow-ups per source intent, and only while the task is open. The follow-up is an
        ordinary open intent: it still needs a Worker slot, the ROE eligibility check and ActionBoundary.
        It does not move `planner_revision`, so the Strategy Agent still re-plans on the refusal.
        """
        with self._connect() as db:
            task = self._task(db, task_id)
            if (not task['bootstrapped'] or task['settling'] or task['status'] in (*_TERMINAL, 'paused')):
                raise ValueError('task is not open for a follow-up')
            exp = task['exploration_id']
            if not db.execute("SELECT 1 FROM nodes WHERE id=? AND exploration_id=? AND kind='intent'",
                              (source_intent_id, exp)).fetchone():
                raise ValueError('follow-up source must be an intent of this task')
            used = db.execute("SELECT COUNT(*) FROM edges e JOIN nodes n ON n.id=e.target "
                              "WHERE e.source=? AND e.relation='derived_from' AND n.origin='verification'",
                              (source_intent_id,)).fetchone()[0]
            requests = tuple(requests)[:max(0, limit - used)]
            if not requests:
                return []
            rooted = [replace(request, parent_id=source_intent_id) for request in requests]
            return self._insert_intents(db, task, tuple(rooted), origin='verification')

    def apply_plan(self, task_id, *, observed_worker_revision, intents=(), proofs=(),
                   findings=(), expected_pause_generation=None):
        """Commit one round without consuming Worker results the Planner never saw."""
        with self._connect() as db:
            task = self._task(db, task_id)
            if (not task['bootstrapped'] or task['settling']
                    or task['status'] in (*_TERMINAL, 'paused')
                    or task['deadline_at'] is not None and time.time() >= task['deadline_at']):
                raise ValueError('task is not open for planning')
            if (expected_pause_generation is not None
                    and task['pause_generation'] != expected_pause_generation):
                raise ValueError('planner execution context has been cancelled')
            if (type(observed_worker_revision) is not int or observed_worker_revision < 0
                    or observed_worker_revision > task['worker_revision']):
                raise ValueError('invalid planner observation revision')
            exp = task['exploration_id']
            created = self._insert_intents(db, task, tuple(intents), origin='planner')
            for finding in findings:
                self._record_planner_finding(db, task_id, exp, finding)
            for goal_id, evidence_id in proofs:
                self._mark_goal_met(db, task_id, goal_id, evidence_id)
            db.execute('UPDATE tasks SET planner_revision=MAX(planner_revision, ?) WHERE id=?',
                       (observed_worker_revision, task_id))
            return created

    def apply_worker_result(self, task_id, intent_id, owner, *, state='done',
                            facts=(), findings=(), proofs=(), expected_pause_generation=None,
                            reason=None, evidence_refs=(), live_observation=True, attempt_outcomes=(), covers_credited=None,
                            coverage_unjudged=False):
        """Commit one Worker result, its evidence and goal proofs atomically."""
        if state not in ('done', 'blocked', 'stopped', 'exhausted'):
            raise ValueError('unknown intent settlement')
        with self._connect() as db:
            task = self._task(db, task_id)
            # A Worker that started before a pause may finish and persist its
            # observation. New actions remain barred by reserve_action().
            if task['status'] in _TERMINAL:
                raise ValueError('task is not open for a worker result')
            if (expected_pause_generation is not None
                    and task['pause_generation'] != expected_pause_generation
                    and task['status'] != 'paused'):
                # A pause followed by an immediate resume must not revive an
                # observation from the old execution context.
                state, facts, findings, proofs = 'stopped', (), (), ()
            exp = task['exploration_id']
            row = db.execute("SELECT 1 FROM nodes WHERE id=? AND exploration_id=? "
                             "AND kind='intent' AND state='running' AND owner=?",
                             (intent_id, exp, _text(owner))).fetchone()
            if row is None:
                raise ValueError('worker does not own a running intent')
            created = []
            for kind, values in (('fact', facts), ('finding', findings)):
                for summary in values:
                    node_id = self._node(db, exp, kind, 'confirmed', _text(summary), 'worker')
                    db.execute('INSERT INTO edges VALUES(?,?,?)', (intent_id, 'yields', node_id))
                    created.append(node_id)
            for goal_id, evidence_index in proofs:
                if type(evidence_index) is not int or not 0 <= evidence_index < len(created):
                    raise ValueError('proof must refer to a new fact or finding')
                self._mark_goal_met(db, task_id, goal_id, created[evidence_index])
            db.execute('UPDATE nodes SET state=?,status_reason=?,completed_at=CURRENT_TIMESTAMP WHERE id=?',
                       (state, reason, intent_id))
            ledger.release_leases(db, task_id, intent_id)
            if state != 'done':
                ledger.record_attempt(db, exp, intent_id, state, reason, attempt_outcomes)
            if state == 'done':
                # Intent completion is not objective completion: only a verified intent covers items, and an
                # objective with no further completion conditions is met once every required item is covered.
                for objective in ledger.record_coverage(db, exp, intent_id, evidence_refs,
                                                        live_observation=live_observation,
                                                        credited=covers_credited, unjudged=coverage_unjudged):
                    if (created and not json.loads(objective['completion_conditions'] or '[]')
                            and db.execute("SELECT state FROM nodes WHERE id=?",
                                           (objective['node_id'],)).fetchone()[0] == 'open'):
                        self._mark_goal_met(db, task_id, objective['node_id'], created[0])
            db.execute('UPDATE tasks SET worker_revision=worker_revision+1 WHERE id=?', (task_id,))
            return created

    @staticmethod
    def _has(db, exploration, predicate):
        # The predicate is a constant selected by the lifecycle caller.
        return db.execute(f'SELECT 1 FROM nodes WHERE exploration_id=? AND {predicate} LIMIT 1',
                          (exploration,)).fetchone() is not None

    @staticmethod
    def _goals_proved(db, exploration):
        return (TaskStore._has(db, exploration, "kind='goal' AND state='met'")
                and not TaskStore._has(db, exploration, "kind='goal' AND state='open'"))

    @staticmethod
    def _terminal(db, task_id, state):
        changed = bool(db.execute(
            "UPDATE tasks SET status=?,settling=0,completed_at=COALESCE(completed_at,CURRENT_TIMESTAMP) "
            "WHERE id=? AND status NOT IN ('done','failed','timeout')",
            (state, task_id),
        ).rowcount)
        if changed:
            db.execute('DELETE FROM resource_leases WHERE task_id=?', (task_id,))
            db.execute(
                "UPDATE nodes SET state='stopped',completed_at=CURRENT_TIMESTAMP "
                "WHERE exploration_id=(SELECT exploration_id FROM tasks WHERE id=?) "
                "AND kind='intent' AND state IN ('open','running')",
                (task_id,),
            )
        return changed

    def settle_goalless(self, task_id):
        with self._connect() as db:
            task = self._task(db, task_id)
            exp = task['exploration_id']
            return (task['bootstrapped'] and not task['queued'] and task['status'] != 'paused'
                    and not self._has(db, exp, "kind='goal' AND state='open'")
                    and not self._has(db, exp, "kind='intent' AND state IN ('open','running')")
                    and self._terminal(db, task_id, 'done')) or False

    def set_terminal(self, task_id, state):
        if state not in _TERMINAL:
            raise ValueError('unknown terminal task state')
        with self._connect() as db:
            return self._terminal(db, task_id, state)

    def show(self, task_id, *, concluded=None):
        """`concluded` says the Run session has ended (it may still be resumable, e.g. after a step limit): open goals are
        then reported as concluded assessments (inconclusive / policy_limited) rather than as work in progress. By default
        only a terminal task status counts as concluded."""
        with self._connect(write=False) as db:
            result = dict(self._task(db, task_id))
            concluded = result['status'] in _TERMINAL if concluded is None else bool(concluded)
            exp = result['exploration_id']
            result['origin_id'] = self._origin(db, exp)
            result['source_task_ids'] = [row[0] for row in db.execute(
                'SELECT source_task_id FROM task_relations WHERE task_id=? ORDER BY source_task_id', (task_id,))]
            for kind in ('goal', 'intent', 'fact', 'finding'):
                result[kind + 's'] = [dict(row) for row in db.execute(
                    'SELECT * FROM nodes WHERE exploration_id=? AND kind=? ORDER BY id', (exp, kind))]
            for intent in result['intents']:
                contract = db.execute('SELECT * FROM intent_contracts WHERE node_id=?',
                                      (intent['id'],)).fetchone()
                if contract is not None:
                    intent.update(self._contract_view(contract))
                    intent['depends_on'] = [row[0] for row in db.execute(
                        "SELECT c.intent_id FROM edges e JOIN intent_contracts c ON c.node_id=e.source "
                        "WHERE e.relation='depends_on' AND e.target=? ORDER BY c.intent_id",
                        (intent['id'],))]
            result['objectives'] = ledger.objective_rows(db, exp)
            # Preserve the historical node ``state`` for callers that use it
            # to schedule work, while exposing the independent customer-facing
            # assessment state on both sides of the Goal/Objective link.
            objective_by_goal = {row['goal_id']: row for row in result['objectives']}
            for goal in result['goals']:
                objective = objective_by_goal.get(goal['id'])
                goal['assessment_state'] = (objective['assessment_state'] if objective is not None else
                                            ledger.assessment_state(node_state=goal['state'], coverage=[]))
                if (concluded and goal['state'] == 'open'
                        and goal['assessment_state'] in {'pending', 'in_progress'}):
                    # A terminal Run did not prove the customer outcome.  This
                    # is intentionally not ``unmet``: no finding is a normal
                    # assessment result, not a failed goal.
                    goal['assessment_state'] = 'inconclusive'
                    if objective is not None:
                        objective['assessment_state'] = 'inconclusive'
            # The latest judgement of a completion claim on each goal (`prove_goal` is a claim; see goal_completion).
            claims = {row['node_id']: json.loads(row['feedback']) for row in db.execute(
                "SELECT r.node_id, r.feedback FROM verification_reports r JOIN nodes n ON n.id=r.node_id "
                "WHERE n.exploration_id=? AND n.kind='goal' AND r.feedback IS NOT NULL", (exp,))}
            blocked_reasons = [str(i.get('status_reason') or 'unknown') for i in result['intents'] if i['state'] == 'blocked']
            scope_refused = [read_label(i['text']) for i in result['intents']
                             if i['state'] == 'blocked' and i.get('status_reason') == self.SCOPE_REFUSAL_REASON]
            capability_refused = [read_label(i['text']) for i in result['intents']
                                  if i['state'] == 'blocked' and i.get('status_reason') == self.CAPABILITY_REFUSAL_REASON]
            execution_errors = sum(1 for reason in blocked_reasons if reason.startswith(('worker_failed', 'execution_error')))
            policy_blocked = sum(1 for reason in blocked_reasons
                                 if reason.startswith(('roe_blocked', 'policy_blocked', 'policy_restricted')))
            other_blocked = len(blocked_reasons) - policy_blocked
            # policy_limited only when policy was the only thing that stopped the work; otherwise the run is inconclusive
            # and its reason counts what failed (e.g. ROE-RS failing closed is not a policy decision).
            failure_summary = dict(sorted(Counter(reason.split(':')[0] if not reason.startswith('observation_unavailable')
                                                  else reason for reason in blocked_reasons).items()))
            for goal in result['goals']:
                objective = objective_by_goal.get(goal['id'])
                claim = claims.get(goal['id'])
                coverage = (objective or {}).get('coverage') or []
                if (concluded and goal['state'] == 'open' and policy_blocked and not other_blocked
                        and not any(c['state'] == 'covered' for c in coverage)
                        and goal['assessment_state'] in {'inconclusive', 'pending', 'in_progress'}
                        and not (claim and claim.get('verdict') == 'verified')):
                    # What could have established the goal was refused by policy, and nothing else established it.
                    goal['assessment_state'] = 'policy_limited'
                    if objective is not None:
                        objective['assessment_state'] = 'policy_limited'
                goal['assessment_reason'] = _assessment_reason(goal, objective, claim, policy_blocked,
                                                               failure_summary if concluded else {}, scope_refused,
                                                               capability_refused)
                goal['assessment_limits'] = _assessment_limits(goal, concluded, scope_refused, capability_refused,
                                                               execution_errors)
                goal['assessment_basis'] = goal['assessment_limits'][0] if goal['assessment_limits'] else _basis_without_limit(goal)
                if objective is not None:
                    objective['assessment_limits'] = goal['assessment_limits']
                    objective['assessment_basis'] = goal['assessment_basis']
                goal['completion_claim'] = claim
                if objective is not None:
                    objective['assessment_reason'] = goal['assessment_reason']
            result['goal_claim_feedback'] = [claims[g['id']] for g in result['goals']
                                             if g['state'] == 'open' and g['id'] in claims]
            result['resource_leases'] = ledger.lease_rows(db, task_id)
            result['verification_feedback'] = [
                {**json.loads(row['feedback'])} for row in db.execute(
                    "SELECT r.feedback FROM verification_reports r JOIN nodes n ON n.id=r.node_id "
                    "WHERE n.exploration_id=? AND n.state='blocked' AND r.feedback IS NOT NULL "
                    "ORDER BY r.updated_at DESC, r.node_id DESC LIMIT 8", (exp,))][::-1]
            result['evidence_count'] = db.execute('SELECT COUNT(*) FROM evidence_objects').fetchone()[0]
            result['scheduling'] = [{**dict(row), 'detail': json.loads(row['detail'])} for row in db.execute(
                'SELECT id,node_id,owner,score,detail,decided_at FROM scheduling_decisions '
                'WHERE task_id=? ORDER BY id DESC LIMIT 50', (task_id,))][::-1]
            result['instruction_log'] = [dict(row) for row in db.execute(
                'SELECT id,text,state,reason,created_at,processing_at,finished_at,intent_ids,superseded_intent_ids '
                'FROM operator_instructions WHERE task_id=? ORDER BY id DESC LIMIT 20', (task_id,))][::-1] \
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operator_instructions'").fetchone() else []
            result['open_goal_ids'] = [g['id'] for g in result['goals'] if g['state'] == 'open']
            result['constraints'] = [dict(row) for row in db.execute(
                "SELECT * FROM constraints WHERE exploration_id=? ORDER BY (kind='deny'),id",
                (exp,))]
            result['edges'] = [dict(row) for row in db.execute(
                'SELECT e.*, t.id AS source_task_id FROM edges e JOIN nodes n ON n.id=e.target '
                'JOIN nodes s ON s.id=e.source JOIN tasks t ON t.exploration_id=s.exploration_id '
                'WHERE n.exploration_id=? '
                'ORDER BY e.source,e.target,e.relation', (exp,))]
            result['actions'] = [dict(row) for row in db.execute(
                'SELECT action_key,intent_id,owner,status,status_code '
                'FROM action_attempts WHERE task_id=? ORDER BY rowid', (task_id,))]
            # Keep the public result self-describing. The action table stores only the
            # idempotency key and status, while the intent is the authoritative
            # method/URL/request description (including active-test metadata).
            intent_text = {
                row['id']: row['text'] for row in db.execute(
                    'SELECT id,text FROM nodes WHERE exploration_id=?', (exp,))
            }
            for action in result['actions']:
                try:
                    intent = json.loads(intent_text.get(action['intent_id'], '{}'))
                except (TypeError, ValueError):
                    intent = {}
                if isinstance(intent, dict) and intent.get('kind') in {'http_get', 'http_request', 'http_write'}:
                    action['method'] = intent.get('method', 'GET')
                    action['url'] = intent.get('url')
                    action['url'] = intent.get('url')
            return result
