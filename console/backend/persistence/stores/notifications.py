import json
from datetime import datetime, timedelta, timezone


class NotificationMixin:

    def _channel_row(self, row) -> dict:
        data = dict(row)
        data["enabled"] = bool(data["enabled"])
        encoded = data["config"]
        if encoded.startswith("fernet:"):
            encoded = self.channel_cipher.decrypt(encoded[7:].encode()).decode()
        data["config"] = json.loads(encoded)
        data["filter"] = json.loads(data["filter"])
        return data


    def _encode_channel_config(self, config):
        encoded = json.dumps(config, ensure_ascii=False).encode()
        return "fernet:" + self.channel_cipher.encrypt(encoded).decode()

    def list_channels(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM notification_channels ORDER BY channel_id").fetchall()
        return [self._channel_row(row) for row in rows]


    def get_channel(self, channel_id: int) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM notification_channels WHERE channel_id = ?", (channel_id,)).fetchone()
        return self._channel_row(row) if row else None


    def create_channel(self, name: str, kind: str, enabled: bool, config: dict, mode: str, flt: dict, rate_per_min: int) -> dict:
        now = self._now()
        with self._lock, self._connect() as db:
            cursor = db.execute(
                "INSERT INTO notification_channels(name, kind, enabled, config, mode, filter, rate_per_min, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (name, kind, int(enabled), self._encode_channel_config(config), mode, json.dumps(flt, ensure_ascii=False), rate_per_min, now, now))
        return self.get_channel(cursor.lastrowid)


    def update_channel(self, channel_id: int, name: str, enabled: bool, config: dict, mode: str, flt: dict, rate_per_min: int) -> dict | None:
        with self._lock, self._connect() as db:
            changed = db.execute(
                "UPDATE notification_channels SET name = ?, enabled = ?, config = ?, mode = ?, filter = ?, rate_per_min = ?, updated_at = ? WHERE channel_id = ?",
                (name, int(enabled), self._encode_channel_config(config), mode, json.dumps(flt, ensure_ascii=False), rate_per_min, self._now(), channel_id)).rowcount
        return self.get_channel(channel_id) if changed else None


    def delete_channel(self, channel_id: int) -> bool:
        with self._lock, self._connect() as db:
            db.execute("DELETE FROM notification_deliveries WHERE channel_id = ?", (channel_id,))
            return db.execute("DELETE FROM notification_channels WHERE channel_id = ?", (channel_id,)).rowcount > 0


    def has_notification_events(self) -> bool:
        with self._connect() as db:
            return db.execute("SELECT 1 FROM notification_events LIMIT 1").fetchone() is not None


    def add_notification_events(self, snapshots: list[dict]) -> list[dict]:
        """Records the alerts not seen before and returns just those (with their event ids)."""
        added = []
        now = self._now()
        with self._lock, self._connect() as db:
            for snapshot in snapshots:
                cursor = db.execute("INSERT OR IGNORE INTO notification_events(alert_id, snapshot, created_at) VALUES (?, ?, ?)",
                                    (snapshot["alert_id"], json.dumps(snapshot, ensure_ascii=False), now))
                if cursor.rowcount:
                    added.append({"event_id": cursor.lastrowid, "snapshot": snapshot})
        return added


    def add_deliveries(self, event_id: int, channel_ids: list[int]) -> None:
        now = self._now()
        with self._lock, self._connect() as db:
            db.executemany("INSERT OR IGNORE INTO notification_deliveries(event_id, channel_id, state, attempts, next_attempt_at, last_error, created_at) VALUES (?, ?, 'pending', 0, ?, '', ?)",
                           [(event_id, channel_id, now, now) for channel_id in channel_ids])


    @staticmethod
    def _after(seconds: float) -> str:
        return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


    def claim_deliveries(self, channel_id: int, limit: int, lease: float) -> list[dict]:
        """Takes up to `limit` deliveries that are due. They are marked `sending` with the lease as their next time, so one that is never finished comes due again."""
        with self._lock, self._connect() as db:
            rows = db.execute(
                "SELECT d.delivery_id, d.event_id, d.attempts, e.snapshot FROM notification_deliveries d JOIN notification_events e ON e.event_id = d.event_id "
                "WHERE d.channel_id = ? AND d.state IN ('pending', 'sending') AND d.next_attempt_at <= ? ORDER BY d.delivery_id LIMIT ?",
                (channel_id, self._now(), limit)).fetchall()
            for row in rows:
                db.execute("UPDATE notification_deliveries SET state = 'sending', attempts = attempts + 1, next_attempt_at = ? WHERE delivery_id = ?", (self._after(lease), row["delivery_id"]))
        return [{"delivery_id": row["delivery_id"], "event_id": row["event_id"], "attempts": row["attempts"] + 1, "snapshot": json.loads(row["snapshot"])} for row in rows]


    def oldest_waiting(self, channel_id: int) -> str | None:
        with self._connect() as db:
            row = db.execute("SELECT MIN(created_at) AS at FROM notification_deliveries WHERE channel_id = ? AND state IN ('pending', 'sending')", (channel_id,)).fetchone()
        return row["at"]


    def _mark(self, ids: list[int], sql: str, args: tuple) -> None:
        if not ids:
            return
        marks = ",".join("?" for _ in ids)
        with self._lock, self._connect() as db:
            db.execute(sql.format(marks=marks), (*args, *ids))


    def mark_sent(self, ids: list[int]) -> None:
        self._mark(ids, "UPDATE notification_deliveries SET state = 'sent', last_error = '', sent_at = ? WHERE delivery_id IN ({marks})", (self._now(),))


    def reschedule_deliveries(self, ids: list[int], delay: float, error: str) -> None:
        self._mark(ids, "UPDATE notification_deliveries SET state = 'pending', next_attempt_at = ?, last_error = ? WHERE delivery_id IN ({marks})", (self._after(delay), error[:500]))


    def defer_deliveries(self, ids: list[int], reason: str) -> None:
        """Puts back what was not sent for a reason that is not a failure (a rate limit, a length limit): the try it was claimed with is given back."""
        self._mark(ids, "UPDATE notification_deliveries SET state = 'pending', attempts = MAX(attempts - 1, 0), next_attempt_at = ?, last_error = ? WHERE delivery_id IN ({marks})", (self._now(), reason[:500]))


    def fail_deliveries(self, ids: list[int], error: str) -> None:
        self._mark(ids, "UPDATE notification_deliveries SET state = 'failed', last_error = ? WHERE delivery_id IN ({marks})", (error[:500],))


    def retry_delivery(self, delivery_id: int) -> bool:
        with self._lock, self._connect() as db:
            return db.execute("UPDATE notification_deliveries SET state = 'pending', attempts = 0, next_attempt_at = ?, last_error = '' WHERE delivery_id = ? AND state = 'failed'", (self._now(), delivery_id)).rowcount > 0


    def list_deliveries(self, channel_id: int | None = None, state: str | None = None, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
        where, args = [], []
        for column, value in (("d.channel_id", channel_id), ("d.state", state)):
            if value is not None:
                where.append(f"{column} = ?")
                args.append(value)
        clause = f" WHERE {' AND '.join(where)}" if where else ""
        with self._connect() as db:
            total = db.execute(f"SELECT COUNT(*) AS n FROM notification_deliveries d{clause}", args).fetchone()["n"]
            rows = db.execute(
                "SELECT d.delivery_id, d.channel_id, c.name AS channel_name, c.kind AS channel_kind, d.state, d.attempts, d.next_attempt_at, d.last_error, d.created_at, d.sent_at, e.snapshot "
                f"FROM notification_deliveries d JOIN notification_events e ON e.event_id = d.event_id LEFT JOIN notification_channels c ON c.channel_id = d.channel_id{clause} "
                "ORDER BY d.delivery_id DESC LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
        return [{**dict(row), "snapshot": json.loads(row["snapshot"])} for row in rows], total


    def delivery_counts(self) -> dict[int, dict]:
        """Per channel: how many deliveries are in each state, and when the last one went out."""
        with self._connect() as db:
            rows = db.execute("SELECT channel_id, state, COUNT(*) AS n, MAX(sent_at) AS last_sent FROM notification_deliveries GROUP BY channel_id, state").fetchall()
        counts: dict[int, dict] = {}
        for row in rows:
            entry = counts.setdefault(row["channel_id"], {"pending": 0, "sending": 0, "sent": 0, "failed": 0, "last_sent_at": None})
            entry[row["state"]] = row["n"]
            if row["last_sent"] and (entry["last_sent_at"] is None or row["last_sent"] > entry["last_sent_at"]):
                entry["last_sent_at"] = row["last_sent"]
        return counts

    # The audit trail. Nothing here edits or removes a row.
