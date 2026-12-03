import json
import sqlite3


class RemediationMixin:

    @staticmethod
    def _remediation(row: sqlite3.Row) -> dict:
        data = dict(row)
        data["techniques"] = json.loads(data.pop("techniques_json"))
        return data


    def create_remediation(self, remediation_id: str, baseline_run_id: str, original_finding_id: str | None, kind: str, scope: str, title: str,
                           description: str | None, techniques: list[str], applied_at: str | None) -> dict:
        now = self._now()
        if kind == "applied" and not applied_at:
            applied_at = now
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO remediations(remediation_id, baseline_run_id, original_finding_id, kind, scope, title, description, techniques_json, applied_at, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (remediation_id, baseline_run_id, original_finding_id, kind, scope, title, description, json.dumps(techniques), applied_at, now),
            )
        return self.get_remediation(remediation_id)


    def get_remediation(self, remediation_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM remediations WHERE remediation_id = ?", (remediation_id,)).fetchone()
        return self._remediation(row) if row else None


    def list_remediations(self, baseline_run_id: str | None = None) -> list[dict]:
        query, args = "SELECT * FROM remediations", ()
        if baseline_run_id:
            query, args = query + " WHERE baseline_run_id = ?", (baseline_run_id,)
        with self._connect() as db:
            rows = db.execute(query + " ORDER BY created_at DESC", args).fetchall()
        return [self._remediation(row) for row in rows]


    def mark_remediation_applied(self, remediation_id: str, applied_at: str | None = None) -> dict | None:
        with self._lock, self._connect() as db:
            db.execute("UPDATE remediations SET kind = 'applied', applied_at = COALESCE(applied_at, ?) WHERE remediation_id = ?",
                       (applied_at or self._now(), remediation_id))
        return self.get_remediation(remediation_id)


    def add_retest(self, retest_id: str, remediation_id: str, retest_run_id: str, retest_finding_id: str | None = None) -> dict:
        with self._lock, self._connect() as db:
            db.execute("INSERT OR IGNORE INTO retests(retest_id, remediation_id, retest_run_id, retest_finding_id, created_at) VALUES (?, ?, ?, ?, ?)",
                       (retest_id, remediation_id, retest_run_id, retest_finding_id, self._now()))
            row = db.execute("SELECT * FROM retests WHERE remediation_id = ? AND retest_run_id = ?", (remediation_id, retest_run_id)).fetchone()
        return dict(row)


    def list_retests(self, remediation_id: str) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM retests WHERE remediation_id = ? ORDER BY created_at DESC, rowid DESC", (remediation_id,)).fetchall()
        return [dict(row) for row in rows]
