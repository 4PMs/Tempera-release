import json


class AlertCaseMixin:

    def alert_statuses(self, alert_ids: list[str]) -> dict[str, dict]:
        """Review state of the alerts that have one; an alert nobody has touched is simply absent (it is `new`)."""
        if not alert_ids:
            return {}
        with self._connect() as db:
            marks = ",".join("?" for _ in alert_ids)
            rows = db.execute(
                f"SELECT alert_id, status, updated_at, updated_by, verdict, assignee "
                f"FROM alert_states WHERE alert_id IN ({marks})",
                alert_ids,
            ).fetchall()
        return {row["alert_id"]: dict(row) for row in rows}


    def set_alert_status(self, alert_ids: list[str], action: str, note: str | None, actor: str) -> int:
        """Acknowledge (new -> acknowledged) or reopen (acknowledged -> new), recording each change.

        An alert already in the target state is left alone and not counted, so repeating a request changes nothing.
        """
        target = {"acknowledge": "acknowledged", "reopen": "new"}[action]
        now = self._now()
        changed = 0
        with self._lock, self._connect() as db:
            for alert_id in dict.fromkeys(alert_ids):
                row = db.execute("SELECT status FROM alert_states WHERE alert_id = ?", (alert_id,)).fetchone()
                current = row["status"] if row else "new"
                # An escalated alert follows its Case; acknowledging or reopening it here would contradict the Case.
                if current == target or current == "escalated":
                    continue
                db.execute(
                    """
                    INSERT INTO alert_states(alert_id, status, updated_at, updated_by) VALUES (?, ?, ?, ?)
                    ON CONFLICT(alert_id) DO UPDATE SET status = excluded.status, updated_at = excluded.updated_at, updated_by = excluded.updated_by
                    """,
                    (alert_id, target, now, actor),
                )
                db.execute(
                    "INSERT INTO alert_history(alert_id, action, from_status, to_status, note, at, by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (alert_id, action, current, target, note, now, actor),
                )
                changed += 1
        return changed

    VERDICTS = {"true_positive", "false_positive", "none"}


    def set_alert_verdict(self, alert_ids: list[str], verdict: str, note: str | None, actor: str) -> int:
        """Record whether alerts were real (`true_positive`), noise (`false_positive`), or clear the call (`none`). Does not change the review status.

        An alert already holding the verdict is left alone and not counted. Each change is kept in the alert's history.
        """
        if verdict not in self.VERDICTS:
            raise ValueError(f"unknown verdict: {verdict}")
        target = None if verdict == "none" else verdict
        now = self._now()
        changed = 0
        with self._lock, self._connect() as db:
            for alert_id in dict.fromkeys(alert_ids):
                row = db.execute("SELECT status, verdict FROM alert_states WHERE alert_id = ?", (alert_id,)).fetchone()
                status = row["status"] if row else "new"
                if (row["verdict"] if row else None) == target:
                    continue
                db.execute(
                    """
                    INSERT INTO alert_states(alert_id, status, updated_at, updated_by, verdict) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(alert_id) DO UPDATE SET verdict = excluded.verdict
                    """,
                    (alert_id, status, now, actor, target),
                )
                db.execute(
                    "INSERT INTO alert_history(alert_id, action, from_status, to_status, note, at, by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (alert_id, f"verdict:{verdict}", status, status, note, now, actor),
                )
                changed += 1
        return changed


    def set_alert_assignee(self, alert_id: str, assignee: str | None, actor: str) -> bool:
        """Record assignment changes while preserving the alert's review state."""
        target = (assignee or "").strip() or None
        now = self._now()
        with self._lock, self._connect() as db:
            row = db.execute("SELECT status, assignee FROM alert_states WHERE alert_id = ?", (alert_id,)).fetchone()
            if (row["assignee"] if row else None) == target:
                return False
            status = row["status"] if row else "new"
            db.execute(
                """
                INSERT INTO alert_states(alert_id, status, updated_at, updated_by, assignee)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(alert_id) DO UPDATE SET assignee = excluded.assignee
                """,
                (alert_id, status, now, actor, target),
            )
            db.execute(
                "INSERT INTO alert_history(alert_id, action, from_status, to_status, note, at, by) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (alert_id, "assign" if target else "unassign", status, status, target, now, actor),
            )
        return True

    # ------------------------------------------------------------------ cases
    CASE_STATUSES = ("open", "investigating", "resolved")
    # action -> (statuses it may start from, status it leads to). Reopening is its own action, never a silent step back.
    CASE_TRANSITIONS = {
        "start": (("open",), "investigating"),
        "resolve": (("open", "investigating"), "resolved"),
        "reopen": (("resolved",), "open"),
    }


    def _case_history_row(self, db, case_id: str, action: str, from_status: str | None, to_status: str | None, note: str | None, at: str, by: str, detail: dict | None = None):
        db.execute(
            "INSERT INTO case_history(case_id, action, from_status, to_status, note, at, by, detail) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (case_id, action, from_status, to_status, note, at, by, json.dumps(detail) if detail else None),
        )


    def _escalate(self, db, alert_ids: list[str], case_id: str, now: str, actor: str):
        """Mark alerts escalated, each with its own history row. An alert already escalated is left as it is."""
        for alert_id in alert_ids:
            row = db.execute("SELECT status FROM alert_states WHERE alert_id = ?", (alert_id,)).fetchone()
            current = row["status"] if row else "new"
            if current == "escalated":
                continue
            db.execute(
                """
                INSERT INTO alert_states(alert_id, status, updated_at, updated_by) VALUES (?, 'escalated', ?, ?)
                ON CONFLICT(alert_id) DO UPDATE SET status = 'escalated', updated_at = excluded.updated_at, updated_by = excluded.updated_by
                """,
                (alert_id, now, actor),
            )
            db.execute(
                "INSERT INTO alert_history(alert_id, action, from_status, to_status, note, at, by) VALUES (?, 'escalate', ?, 'escalated', ?, ?, ?)",
                (alert_id, current, case_id, now, actor),
            )


    def _link_alerts(self, db, case_id: str, alert_ids: list[str], now: str, actor: str, move: bool = False) -> tuple[list[str], list[str]]:
        """Link alerts to a Case; returns (ids newly linked, ids moved here from another Case).

        An alert that is in another Case is a conflict, unless `move` is set: then it leaves that Case (which records it) and joins this one.
        """
        fresh, moved = [], []
        for alert_id in dict.fromkeys(alert_ids):
            row = db.execute("SELECT case_id FROM case_alerts WHERE alert_id = ?", (alert_id,)).fetchone()
            if row and row["case_id"] != case_id:
                if not move:
                    raise ValueError(f"alert {alert_id} is already in case {row['case_id']}")
                db.execute("DELETE FROM case_alerts WHERE alert_id = ?", (alert_id,))
                db.execute("UPDATE cases SET updated_at = ? WHERE case_id = ?", (now, row["case_id"]))
                self._case_history_row(db, row["case_id"], "move_out", None, None, None, now, actor, {"alert_id": alert_id, "to_case": case_id})
                self._case_history_row(db, case_id, "move_in", None, None, None, now, actor, {"alert_id": alert_id, "from_case": row["case_id"]})
                moved.append(alert_id)
            elif row:
                continue
            else:
                fresh.append(alert_id)
            db.execute("INSERT INTO case_alerts(alert_id, case_id, linked_at, linked_by) VALUES (?, ?, ?, ?)", (alert_id, case_id, now, actor))
        self._escalate(db, fresh, case_id, now, actor)
        return fresh, moved


    def create_case(self, case_id: str, title: str, description: str | None, severity: str, alert_ids: list[str], actor: str) -> dict:
        now = self._now()
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO cases(case_id, title, description, severity, status, created_at, created_by, updated_at) VALUES (?, ?, ?, ?, 'open', ?, ?, ?)",
                (case_id, title, description, severity, now, actor, now),
            )
            linked, _ = self._link_alerts(db, case_id, alert_ids, now, actor)
            self._case_history_row(db, case_id, "create", None, "open", None, now, actor, {"count": len(linked)})
        return self.get_case(case_id)


    def add_case_alerts(self, case_id: str, alert_ids: list[str], severity: str | None, actor: str, move: bool = False) -> dict | None:
        """Raises ValueError for an alert already in another Case (unless `move`); nothing is linked then."""
        now = self._now()
        with self._lock, self._connect() as db:
            row = db.execute("SELECT severity, status FROM cases WHERE case_id = ?", (case_id,)).fetchone()
            if row is None:
                return None
            linked, moved = self._link_alerts(db, case_id, alert_ids, now, actor, move)
            if linked or moved:
                order = ("critical", "high", "low", "info")
                worst = min([row["severity"], *([severity] if severity else [])], key=order.index)
                db.execute("UPDATE cases SET severity = ?, updated_at = ? WHERE case_id = ?", (worst, now, case_id))
            if linked:
                self._case_history_row(db, case_id, "add_alerts", None, None, None, now, actor, {"count": len(linked)})
        return self.get_case(case_id)


    def remove_case_alerts(self, case_id: str, alert_ids: list[str], actor: str) -> dict | None:
        """Take alerts out of a Case. Each goes back to the review state it had before it was escalated. Raises ValueError for one not in this Case."""
        now = self._now()
        with self._lock, self._connect() as db:
            if db.execute("SELECT 1 FROM cases WHERE case_id = ?", (case_id,)).fetchone() is None:
                return None
            ids = list(dict.fromkeys(alert_ids))
            for alert_id in ids:
                if db.execute("SELECT 1 FROM case_alerts WHERE alert_id = ? AND case_id = ?", (alert_id, case_id)).fetchone() is None:
                    raise ValueError(f"alert {alert_id} is not in case {case_id}")
            for alert_id in ids:
                db.execute("DELETE FROM case_alerts WHERE alert_id = ?", (alert_id,))
                before = db.execute("SELECT from_status FROM alert_history WHERE alert_id = ? AND action = 'escalate' ORDER BY history_id DESC LIMIT 1", (alert_id,)).fetchone()
                restored = before["from_status"] if before else "new"
                db.execute("UPDATE alert_states SET status = ?, updated_at = ?, updated_by = ? WHERE alert_id = ?", (restored, now, actor, alert_id))
                db.execute(
                    "INSERT INTO alert_history(alert_id, action, from_status, to_status, note, at, by) VALUES (?, 'release', 'escalated', ?, ?, ?, ?)",
                    (alert_id, restored, case_id, now, actor),
                )
            if ids:
                db.execute("UPDATE cases SET updated_at = ? WHERE case_id = ?", (now, case_id))
                self._case_history_row(db, case_id, "remove_alerts", None, None, None, now, actor, {"count": len(ids)})
        return self.get_case(case_id)


    def update_case(self, case_id: str, title: str | None, description: str | None, actor: str, clear_description: bool = False) -> dict | None:
        """Rename a Case and/or change its description. What changed is recorded (the old title, whether the description changed)."""
        now = self._now()
        with self._lock, self._connect() as db:
            row = db.execute("SELECT title, description FROM cases WHERE case_id = ?", (case_id,)).fetchone()
            if row is None:
                return None
            detail: dict = {}
            if title is not None and title != row["title"]:
                db.execute("UPDATE cases SET title = ? WHERE case_id = ?", (title, case_id))
                detail["title"] = {"from": row["title"], "to": title}
            new_description = None if clear_description else description
            if (description is not None or clear_description) and new_description != row["description"]:
                db.execute("UPDATE cases SET description = ? WHERE case_id = ?", (new_description, case_id))
                detail["description"] = True
            if detail:
                db.execute("UPDATE cases SET updated_at = ? WHERE case_id = ?", (now, case_id))
                self._case_history_row(db, case_id, "edit", None, None, None, now, actor, detail)
        return self.get_case(case_id)


    def transition_case(self, case_id: str, action: str, note: str | None, actor: str) -> dict | None:
        """Raises ValueError when the Case's current status does not allow the action."""
        sources, target = self.CASE_TRANSITIONS[action]
        now = self._now()
        with self._lock, self._connect() as db:
            row = db.execute("SELECT status FROM cases WHERE case_id = ?", (case_id,)).fetchone()
            if row is None:
                return None
            if row["status"] not in sources:
                raise ValueError(f"cannot {action} a case that is {row['status']}")
            db.execute("UPDATE cases SET status = ?, updated_at = ? WHERE case_id = ?", (target, now, case_id))
            self._case_history_row(db, case_id, action, row["status"], target, note, now, actor)
        return self.get_case(case_id)


    def case_of_alerts(self, alert_ids: list[str]) -> dict[str, str]:
        if not alert_ids:
            return {}
        with self._connect() as db:
            marks = ",".join("?" for _ in alert_ids)
            rows = db.execute(f"SELECT alert_id, case_id FROM case_alerts WHERE alert_id IN ({marks})", alert_ids).fetchall()
        return {row["alert_id"]: row["case_id"] for row in rows}
