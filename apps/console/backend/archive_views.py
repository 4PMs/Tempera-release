"""Queries shared with the Console, restricted to archived records."""
import json


class ArchiveViews:
    def run_report(self, run_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT run_id, revision, doc, updated_at, updated_by FROM run_reports WHERE run_id=?",
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["payload"] = json.loads(item.pop("doc"))
        return item

    def save_run_report(self, run_id: str, payload: dict, updated_by: str = "agent") -> dict:
        """Persist one immutable Run snapshot idempotently; the API and exports read this same payload."""
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        now = self._now()
        with self._connect() as db:
            current = db.execute(
                "SELECT revision, doc, updated_at, updated_by FROM run_reports WHERE run_id=?",
                (run_id,),
            ).fetchone()
            if current is not None and current["doc"] == encoded:
                return {
                    "run_id": run_id,
                    "revision": current["revision"],
                    "updated_at": current["updated_at"],
                    "updated_by": current["updated_by"],
                    "payload": payload,
                }
            revision = (int(current["revision"]) + 1) if current is not None else 1
            db.execute(
                """INSERT INTO run_reports(run_id, revision, doc, updated_at, updated_by)
                   VALUES(?, ?, ?, ?, ?)
                   ON CONFLICT(run_id) DO UPDATE SET revision=excluded.revision,
                     doc=excluded.doc, updated_at=excluded.updated_at, updated_by=excluded.updated_by""",
                (run_id, revision, encoded, now, updated_by),
            )
        return {
            "run_id": run_id,
            "revision": revision,
            "updated_at": now,
            "updated_by": updated_by,
            "payload": payload,
        }

    def run_wrapup(self, run_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT run_id, status, attempts, mode, model, report_json, error, updated_at FROM run_wrapups WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["report"] = json.loads(item.pop("report_json")) if item.get("report_json") else None
        return item

    def run_labels(self) -> dict[str, dict]:
        with self._connect() as db:
            rows = db.execute("SELECT r.run_id, l.label, l.tags_json FROM run_labels r JOIN job_labels l ON l.job_id=r.job_id").fetchall()
        return {row["run_id"]: {"label": row["label"], "tags": json.loads(row["tags_json"])} for row in rows}

    def run_stop(self, run_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT reason, at FROM run_stops WHERE run_id=?", (run_id,)).fetchone()
        return dict(row) if row else None

    def list_custom_tools(self, environment: str | None = None) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT name, description, created_at, kind, exec FROM custom_tools ORDER BY created_at").fetchall()
            settings = {row["name"]: bool(row["enabled"]) for row in db.execute("SELECT name, enabled FROM tool_settings")}
            if environment:
                settings.update({row["name"]: bool(row["enabled"]) for row in db.execute(
                    "SELECT name, enabled FROM environment_tool_settings WHERE environment = ?", (environment,)
                )})
        return [
            {"name": row["name"], "description": row["description"], "created_at": row["created_at"], "enabled": settings.get(row["name"], True),
             "kind": row["kind"] or "command", "exec": json.loads(row["exec"]) if row["exec"] else {}}
            for row in rows
        ]

    def list_library_findings(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT library_id, title, finding, source_run, created_at, created_by FROM report_library ORDER BY created_at DESC").fetchall()
        return [{**dict(row), "finding": json.loads(row["finding"])} for row in rows]

    def list_scenario_control_links(self) -> dict[str, list[str]]:
        with self._connect() as db:
            rows = db.execute("SELECT scenario_id, control_ids_json FROM scenario_control_links").fetchall()
        return {row["scenario_id"]: json.loads(row["control_ids_json"]) for row in rows}

    def list_cases(self, status: str | None = None) -> list[dict]:
        query = "SELECT c.*, (SELECT COUNT(*) FROM case_alerts a WHERE a.case_id = c.case_id) AS alert_count FROM cases c"
        args: tuple = ()
        if status:
            query, args = query + " WHERE c.status = ?", (status,)
        with self._connect() as db:
            rows = db.execute(query + " ORDER BY c.updated_at DESC, c.case_id", args).fetchall()
        return [dict(row) for row in rows]

    def get_case(self, case_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
            if row is None:
                return None
            alert_ids = [r["alert_id"] for r in db.execute("SELECT alert_id FROM case_alerts WHERE case_id = ? ORDER BY linked_at, alert_id", (case_id,))]
            history = [dict(r) for r in db.execute(
                "SELECT action, from_status, to_status, note, at, by, detail FROM case_history WHERE case_id = ? ORDER BY history_id", (case_id,)
            )]
        for item in history:
            item["detail"] = json.loads(item["detail"]) if item["detail"] else None
        return {**dict(row), "alert_ids": alert_ids, "history": history}

    def alert_history(self, alert_id: str) -> list[dict]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT action, from_status, to_status, note, at, by FROM alert_history WHERE alert_id = ? ORDER BY history_id", (alert_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def weakness_reviews(self, run_id: str) -> dict[str, dict]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT cwe_id, status, note, reviewed_at, reviewed_by FROM weakness_reviews WHERE run_id = ?",
                (run_id,),
            ).fetchall()
        return {str(row["cwe_id"]): dict(row) for row in rows}

    def set_weakness_review(self, run_id: str, cwe_id: str, status: str, note: str | None, actor: str) -> dict | None:
        reviewed_at = self._now()
        with self._lock, self._connect() as db:
            written = db.execute(
                """
                INSERT INTO weakness_reviews(run_id, cwe_id, status, note, reviewed_at, reviewed_by)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, cwe_id) DO UPDATE SET
                    status = excluded.status,
                    note = excluded.note,
                    reviewed_at = excluded.reviewed_at,
                    reviewed_by = excluded.reviewed_by
                """,
                (run_id, cwe_id, status, note, reviewed_at, actor),
            ).rowcount
        return {"run_id": run_id, "cwe_id": cwe_id, "status": status, "note": note, "reviewed_at": reviewed_at, "reviewed_by": actor} if written else None

    def set_setting(self, key: str, value: str) -> None:
        with self._lock, self._connect() as db:
            db.execute("INSERT INTO app_settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    def get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as db:
            row = db.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default
