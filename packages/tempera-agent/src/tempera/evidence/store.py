"""Content-addressed filtered evidence and ARTEX-style standalone findings."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

from tempera.agent.action_boundary import ActionOutcome
from tempera.db.tasks import TaskStore

_ROLES = frozenset({'baseline', 'proof', 'verification', 'supporting'})
_SEVERITIES = frozenset({'critical', 'high', 'medium', 'low'})
_STATUSES = frozenset({
    'pending', 'in_progress', 'confirmed', 'rejected', 'inconclusive',
    'resolved', 'fixed', 'false_positive', 'ignored', 'duplicate', 'risk_accepted',
})


class EvidenceStore:
    """Retain response bodies released by the action boundary.

    A released body is always ROE-RS-filtered. Filter failures are recorded as
    action metadata only; the original response never enters this store.
    """

    def __init__(self, directory: Path, tasks: TaskStore):
        self.directory = Path(directory)
        self.tasks = tasks

    def _path(self, digest: str) -> Path:
        if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise ValueError('invalid evidence hash')
        return self.directory / 'blobs' / digest[:2] / f'{digest}.bin'

    def put_response(self, outcome: ActionOutcome) -> str:
        if not isinstance(outcome, ActionOutcome) or outcome.status != 'filtered':
            raise ValueError('only filtered action outcomes can become evidence')
        body = outcome.body
        if type(body) is not bytes or len(body) > 1024 * 1024:
            raise ValueError('invalid filtered evidence body')
        digest = hashlib.sha256(body).hexdigest()
        path = self._path(digest)
        if path.exists():
            self._verify_settled(path, digest, len(body))
        else:
            stage = self.directory / '.staging'
            stage.mkdir(parents=True, exist_ok=True)
            name = None
            try:
                with tempfile.NamedTemporaryFile(dir=stage, prefix='body-', delete=False) as file:
                    name = Path(file.name)
                    file.write(body)
                    file.flush()
                    os.fsync(file.fileno())
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists():
                    self._verify_settled(path, digest, len(body))
                else:
                    try:
                        os.replace(name, path)
                        name = None
                    except PermissionError:
                        # Windows refuses to replace a file another writer of the same content-addressed blob is installing
                        # or reading. The bytes are identical by construction, so accept that blob only if it verifies; any
                        # other failure (the target is still missing, or its content is wrong) is raised as before.
                        if not path.exists():
                            raise
                        self._verify_settled(path, digest, len(body))
            finally:
                if name is not None:
                    name.unlink(missing_ok=True)
        with self.tasks._connect() as db:
            db.execute('INSERT OR IGNORE INTO evidence_objects(sha256,byte_length) VALUES(?,?)',
                       (digest, len(body)))
            row = db.execute('SELECT byte_length FROM evidence_objects WHERE sha256=?',
                             (digest,)).fetchone()
            if row[0] != len(body):
                raise ValueError('evidence metadata conflict')
        return digest

    @classmethod
    def _verify_settled(cls, path: Path, digest: str, length: int) -> bytes:
        """Verify a blob that a concurrent writer of the same content may be installing (Windows denies access meanwhile).

        Only a transient access denial is retried, for a bounded time; a missing blob or a content mismatch is raised at once."""
        deadline = time.monotonic() + 2.0
        while True:
            try:
                return cls._verify(path, digest, length)
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.005)

    @staticmethod
    def _verify(path: Path, digest: str, length: int) -> bytes:
        body = path.read_bytes()
        if len(body) != length or hashlib.sha256(body).hexdigest() != digest:
            raise ValueError('evidence integrity check failed')
        return body

    def read(self, digest: str) -> bytes:
        with self.tasks._connect(write=False) as db:
            row = db.execute('SELECT byte_length FROM evidence_objects WHERE sha256=?',
                             (digest,)).fetchone()
        if row is None:
            raise ValueError('unknown evidence object')
        return self._verify(self._path(digest), digest, row[0])

    def read_traffic_captures(self, *, task_id: int, intent_id: int,
                              digest: str) -> tuple[dict, ...]:
        """Return persisted capture metadata without writing or inferring fields."""
        with self.tasks._connect(write=False) as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='traffic_captures'"
            ).fetchone():
                return ()
            columns = {row[1] for row in db.execute("PRAGMA table_info(traffic_captures)")}
            action_id = "action_id" if "action_id" in columns else "NULL AS action_id"
            rows = db.execute(
                f"SELECT id AS capture_id,task_id,intent_id,{action_id},request_digest,status_code,"
                "response_sha256,captured_at FROM traffic_captures "
                "WHERE task_id=? AND intent_id=? AND response_sha256=? ORDER BY id",
                (task_id, intent_id, digest),
            ).fetchall()
            return tuple(dict(row) for row in rows)

    def record_finding(self, task_id: int, node_id: int, *, name: str, severity: str,
                       summary: str, evidence: tuple[tuple[str, str], ...],
                       asset_ids: tuple[int, ...] = ()) -> int:
        if severity not in _SEVERITIES or not all(
            isinstance(value, str) and value.strip() for value in (name, summary)
        ):
            raise ValueError('invalid finding details')
        if not evidence:
            raise ValueError('Finding에는 하나 이상의 검증된 evidence가 필요합니다')
        if len(set(asset_ids)) != len(asset_ids) or len({h for h, _ in evidence}) != len(evidence):
            raise ValueError('duplicate finding association')
        for digest, role in evidence:
            if role not in _ROLES:
                raise ValueError('invalid evidence role')
            self.read(digest)  # Verify before a finding can reference the body.
        with self.tasks._connect() as db:
            task = self.tasks._task(db, task_id)
            if not db.execute("SELECT 1 FROM nodes WHERE id=? AND exploration_id=? "
                              "AND kind='finding' AND state='confirmed'",
                              (node_id, task['exploration_id'])).fetchone():
                raise ValueError('finding node must belong to task')
            for asset_id in asset_ids:
                if not db.execute('SELECT 1 FROM task_asset_links WHERE task_id=? AND asset_id=?',
                                  (task_id, asset_id)).fetchone():
                    raise ValueError('finding asset must be linked to task')
            finding_id = db.execute('INSERT INTO finding_records '
                                    '(task_id,node_id,name,severity,summary) VALUES(?,?,?,?,?)',
                                    (task_id, node_id, name.strip(), severity, summary.strip())).lastrowid
            for position, (digest, role) in enumerate(evidence):
                db.execute('INSERT INTO finding_evidence VALUES(?,?,?,?)',
                           (finding_id, digest, role, position))
            for asset_id in asset_ids:
                db.execute('INSERT INTO finding_assets VALUES(?,?)', (finding_id, asset_id))
            return finding_id

    def bind_evidence(self, finding_id: int, digest: str, role: str) -> bool:
        if role not in _ROLES:
            raise ValueError('invalid evidence role')
        self.read(digest)
        with self.tasks._connect() as db:
            if not db.execute('SELECT 1 FROM finding_records WHERE id=?', (finding_id,)).fetchone():
                raise ValueError('unknown finding')
            position = db.execute('SELECT COUNT(*) FROM finding_evidence WHERE finding_id=?',
                                  (finding_id,)).fetchone()[0]
            changed = bool(db.execute('INSERT OR IGNORE INTO finding_evidence VALUES(?,?,?,?)',
                                      (finding_id, digest, role, position)).rowcount)
            if changed:
                db.execute('UPDATE finding_records SET evidence_version=evidence_version+1 '
                           'WHERE id=?', (finding_id,))
            return changed

    def set_status(self, finding_id: int, status: str, *, mode: str | None = None) -> bool:
        if status not in _STATUSES:
            raise ValueError('unknown finding status')
        with self.tasks._connect() as db:
            current = db.execute(
                'SELECT status FROM finding_records WHERE id=?', (finding_id,)
            ).fetchone()
            if current is None:
                raise ValueError('unknown finding')
            if mode is not None:
                from tempera.verification.state import validate_finding_transition
                validate_finding_transition(current['status'], status, mode)
            if status == 'confirmed':
                if not db.execute(
                    'SELECT 1 FROM finding_evidence WHERE finding_id=? LIMIT 1',
                    (finding_id,),
                ).fetchone():
                    raise ValueError('evidence가 없는 Finding은 확정할 수 없습니다')
            return bool(db.execute('UPDATE finding_records SET status=? WHERE id=? AND status!=?',
                                   (status, finding_id, status)).rowcount)

    def show_finding(self, finding_id: int) -> dict:
        with self.tasks._connect(write=False) as db:
            finding = db.execute('SELECT * FROM finding_records WHERE id=?',
                                 (finding_id,)).fetchone()
            if finding is None:
                raise ValueError('unknown finding')
            result = dict(finding)
            result['evidence'] = [dict(row) for row in db.execute(
                'SELECT sha256,role,position FROM finding_evidence '
                'WHERE finding_id=? ORDER BY position', (finding_id,))]
            result['asset_ids'] = [row[0] for row in db.execute(
                'SELECT asset_id FROM finding_assets WHERE finding_id=? ORDER BY asset_id',
                (finding_id,))]
            return result

    def list_findings(self, task_id: int) -> list[dict]:
        with self.tasks._connect(write=False) as db:
            self.tasks._task(db, task_id)
            rows = db.execute(
                "SELECT fr.id,fr.name,fr.severity,fr.summary,fr.status,fr.cwe_id,fr.cvss_vector,fr.cvss_rationale,"
                "(SELECT n.id FROM edges e JOIN nodes n ON n.id=e.source "
                " WHERE e.target=fr.node_id AND e.relation='yields' AND n.kind='intent' "
                " ORDER BY n.id LIMIT 1) AS source_intent_id,"
                "(SELECT n.text FROM edges e JOIN nodes n ON n.id=e.source "
                " WHERE e.target=fr.node_id AND e.relation='yields' AND n.kind='intent' "
                " ORDER BY n.id LIMIT 1) AS source_intent,"
                "(SELECT a.asset_key FROM finding_assets fa JOIN assets a ON a.id=fa.asset_id "
                " WHERE fa.finding_id=fr.id AND a.kind='endpoint' ORDER BY a.id LIMIT 1) AS endpoint_url "
                "FROM finding_records fr WHERE fr.task_id=? AND fr.status='confirmed' ORDER BY fr.id",
                (task_id,),
            ).fetchall()
            findings = []
            for row in rows:
                finding = dict(row)
                try:
                    intent = json.loads(finding.pop("source_intent") or "{}")
                except (TypeError, ValueError):
                    intent = {}
                endpoint_url = finding.pop("endpoint_url", None)
                finding["target_url"] = (intent.get("url") if isinstance(intent, dict) else None) or endpoint_url
                findings.append(finding)
            return findings
