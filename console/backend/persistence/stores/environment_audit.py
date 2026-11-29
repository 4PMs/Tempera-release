import json
import sqlite3

from .. import audit as audit_log


class EnvironmentAuditMixin:
    @staticmethod
    def _audit_row(row) -> dict:
        data = dict(row)
        data["changes"] = json.loads(data["changes"])
        data["detail"] = json.loads(data["detail"])
        return data

    def add_audit(self, actor: str, action: str, entity_type: str, entity_id: str, changes: list | None = None, detail: dict | None = None, request_id: str | None = None) -> dict:
        """Append one row to the trail, chained to the last one. A `request_id` makes this idempotent:
        a retried request (same id) across threads or store instances always lands on the one row
        that request first wrote, never a second one, even when the retries race each other."""
        with self._lock, self._connect() as db:
            if request_id:
                existing = db.execute("SELECT * FROM audit_log WHERE request_id = ?", (request_id,)).fetchone()
                if existing is not None:
                    return self._audit_row(existing)
            last = db.execute("SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
            row = {"seq": (last["seq"] + 1) if last else 1, "at": self._now(), "actor": actor, "action": action, "entity_type": entity_type, "entity_id": entity_id,
                   "changes": changes or [], "detail": detail or {}, "request_id": request_id}
            previous = last["hash"] if last else audit_log.GENESIS
            row["prev_hash"], row["hash"] = previous, audit_log.row_hash(previous, row)
            try:
                db.execute("INSERT INTO audit_log(seq, at, actor, action, entity_type, entity_id, changes, detail, prev_hash, hash, request_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (row["seq"], row["at"], actor, action, entity_type, entity_id, json.dumps(row["changes"], ensure_ascii=False), json.dumps(row["detail"], ensure_ascii=False), previous, row["hash"], request_id))
            except sqlite3.IntegrityError:
                # Another thread or store instance raced us -- for the same request_id, its row is the
                # answer; a seq collision from an unrelated write is a real conflict, so it still raises.
                existing = request_id and db.execute("SELECT * FROM audit_log WHERE request_id = ?", (request_id,)).fetchone()
                if existing is None:
                    raise
                return self._audit_row(existing)
        return row

    def list_audit(self, entity_type: str | None = None, entity_id: str | None = None, limit: int = 100, before: int | None = None) -> list[dict]:
        """The newest rows first, of one entity or of all, and older than `before` (a `seq`) to page back."""
        clauses, values = [], []
        if entity_type:
            clauses.append("entity_type = ?")
            values.append(entity_type)
        if entity_id:
            clauses.append("entity_id = ?")
            values.append(entity_id)
        if before:
            clauses.append("seq < ?")
            values.append(before)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as db:
            rows = db.execute(f"SELECT * FROM audit_log {where} ORDER BY seq DESC LIMIT ?", (*values, limit)).fetchall()
        return [self._audit_row(row) for row in rows]

    def verify_audit(self) -> dict:
        """Walk the whole chain: a row that is missing, changed, or out of place is where it breaks. `ok` only says that nothing was altered since it was written."""
        with self._connect() as db:
            rows = db.execute("SELECT * FROM audit_log ORDER BY seq").fetchall()
        previous, expected = audit_log.GENESIS, 1
        for raw in rows:
            row = self._audit_row(raw)
            if row["seq"] != expected:
                return {"ok": False, "checked": expected - 1, "broken_at": expected, "reason": "missing"}
            if row["prev_hash"] != previous or audit_log.row_hash(previous, row) != row["hash"]:
                return {"ok": False, "checked": expected - 1, "broken_at": row["seq"], "reason": "altered"}
            previous, expected = row["hash"], expected + 1
        return {"ok": True, "checked": len(rows), "broken_at": None, "reason": None}
