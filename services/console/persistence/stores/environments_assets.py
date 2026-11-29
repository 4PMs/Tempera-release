import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from packages.contracts.models import canonical_environment_type
from .. import db as sqlite_db
from .. import audit as audit_log
from .. import schema


class EnvironmentAssetMixin:

    def _asset_details(self, db, environment_id: str, asset_id: str, row) -> dict:
        result = dict(row)
        result["interfaces"] = [dict(item) for item in db.execute("SELECT id,name,mac_address,platform,created_at FROM environment_asset_interfaces WHERE environment_id=? AND asset_id=? ORDER BY created_at, rowid", (environment_id, asset_id)).fetchall()]
        result["ip_addresses"] = [dict(item) for item in db.execute("SELECT id,address,interface_id,is_primary,created_at FROM environment_asset_ip_addresses WHERE environment_id=? AND asset_id=? ORDER BY is_primary DESC, created_at, rowid", (environment_id, asset_id)).fetchall()]
        return result

    def _replace_asset_details(self, db, environment_id: str, asset_id: str, ip_addresses: list[str], interface_name: str | None, platform: str | None):
        db.execute("DELETE FROM environment_asset_ip_addresses WHERE environment_id=? AND asset_id=?", (environment_id, asset_id))
        db.execute("DELETE FROM environment_asset_interfaces WHERE environment_id=? AND asset_id=?", (environment_id, asset_id))
        interface_id = None
        if interface_name:
            interface_id = "if-" + interface_name.strip().lower().replace(" ", "-")[:60]
            db.execute("INSERT INTO environment_asset_interfaces(environment_id,asset_id,id,name,platform,created_at) VALUES (?,?,?,?,?,?)", (environment_id, asset_id, interface_id, interface_name.strip(), platform, self._now()))
        for index, address in enumerate(dict.fromkeys(item.strip() for item in ip_addresses if item and item.strip())):
            db.execute("INSERT INTO environment_asset_ip_addresses(environment_id,asset_id,id,address,interface_id,is_primary,created_at) VALUES (?,?,?,?,?,?,?)", (environment_id, asset_id, f"ip-{index + 1}", address, interface_id, int(index == 0), self._now()))

    def add_environment_asset(self, environment_id: str, asset_id: str, name: str, asset_type: str,
                              address: str | None = None, description: str | None = None,
                              ip_addresses: list[str] | None = None, interface_name: str | None = None,
                              platform: str | None = None) -> dict | None:
        with self._lock, self._connect() as db:
            try:
                db.execute(
                    "INSERT INTO environment_assets(environment_id,id,name,asset_type,address,description,created_at,platform) VALUES (?,?,?,?,?,?,?,?)",
                    (environment_id, asset_id, name, asset_type, address, description, self._now(), platform),
                )
            except sqlite3.IntegrityError:
                return None
            self._replace_asset_details(db, environment_id, asset_id, ip_addresses or ([address] if address else []), interface_name, platform)
            row = db.execute("SELECT * FROM environment_assets WHERE environment_id=? AND id=?", (environment_id, asset_id)).fetchone()
            return self._asset_details(db, environment_id, asset_id, row)

    def upsert_discovered_asset(self, environment_id: str, asset_id: str, name: str, asset_type: str, address: str | None, description: str | None, ip_addresses: list[str], interface_name: str | None, platform: str | None, source: str) -> tuple[dict, bool]:
        now = self._now()
        with self._lock, self._connect() as db:
            existed = db.execute("SELECT 1 FROM environment_assets WHERE environment_id=? AND id=?", (environment_id, asset_id)).fetchone() is not None
            db.execute("INSERT INTO environment_assets(environment_id,id,name,asset_type,address,description,created_at,discovery_source,last_seen_at,updated_at,platform) VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(environment_id,id) DO UPDATE SET name=excluded.name,asset_type=excluded.asset_type,address=excluded.address,description=excluded.description,discovery_source=excluded.discovery_source,last_seen_at=excluded.last_seen_at,updated_at=excluded.updated_at,platform=excluded.platform", (environment_id, asset_id, name, asset_type, address, description, now, source, now, now, platform))
            self._replace_asset_details(db, environment_id, asset_id, ip_addresses, interface_name, platform)
            row = db.execute("SELECT * FROM environment_assets WHERE environment_id=? AND id=?", (environment_id, asset_id)).fetchone()
            return self._asset_details(db, environment_id, asset_id, row), not existed

    def record_environment_discovery_status(self, environment_id: str, provider: str, parent_asset_id: str, outcome: str, candidate_count: int = 0, error: str | None = None) -> None:
        with self._lock, self._connect() as db:
            db.execute("INSERT INTO environment_discovery_status(environment_id,provider,parent_asset_id,attempted_at,outcome,candidate_count,error) VALUES (?,?,?,?,?,?,?) ON CONFLICT(environment_id,provider,parent_asset_id) DO UPDATE SET attempted_at=excluded.attempted_at,outcome=excluded.outcome,candidate_count=excluded.candidate_count,error=excluded.error", (environment_id, provider, parent_asset_id, self._now(), outcome, candidate_count, error))

    def list_environment_discovery_status(self, environment_id: str) -> list[dict]:
        with self._connect() as db:
            return [dict(row) for row in db.execute("SELECT provider,parent_asset_id,attempted_at,outcome,candidate_count,error FROM environment_discovery_status WHERE environment_id=? ORDER BY attempted_at DESC", (environment_id,)).fetchall()]

    def set_discovered_asset_parent(self, environment_id: str, link_id: str, parent_id: str, asset_id: str) -> dict | None:
        with self._lock, self._connect() as db:
            row = db.execute("INSERT INTO environment_asset_links(environment_id,id,from_asset_id,to_asset_id,label,created_at) VALUES (?,?,?,?,'hosts',?) ON CONFLICT(environment_id,id) DO UPDATE SET from_asset_id=excluded.from_asset_id WHERE environment_asset_links.label='hosts' AND environment_asset_links.to_asset_id=excluded.to_asset_id AND environment_asset_links.from_asset_id<>excluded.from_asset_id RETURNING *", (environment_id, link_id, parent_id, asset_id, self._now())).fetchone()
        return dict(row) if row else None

    def set_discovered_socket_activation(self, environment_id: str, link_id: str, socket_id: str, service_id: str | None) -> dict | None:
        with self._lock, self._connect() as db:
            if service_id is None:
                db.execute("DELETE FROM environment_asset_links WHERE environment_id=? AND id=? AND from_asset_id=? AND label='activates'", (environment_id, link_id, socket_id))
                return None
            row = db.execute("INSERT INTO environment_asset_links(environment_id,id,from_asset_id,to_asset_id,label,created_at) VALUES (?,?,?,?,'activates',?) ON CONFLICT(environment_id,id) DO UPDATE SET to_asset_id=excluded.to_asset_id WHERE environment_asset_links.label='activates' AND environment_asset_links.from_asset_id=excluded.from_asset_id AND environment_asset_links.to_asset_id<>excluded.to_asset_id RETURNING *", (environment_id, link_id, socket_id, service_id, self._now())).fetchone()
        return dict(row) if row else None


    def list_environment_assets(self, environment_id: str) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM environment_assets WHERE environment_id=? ORDER BY created_at, rowid",
                              (environment_id,)).fetchall()
            return [self._asset_details(db, environment_id, str(row["id"]), row) for row in rows]


    def update_environment_asset(self, environment_id: str, asset_id: str, name: str, asset_type: str,
                                 address: str | None, description: str | None,
                                 ip_addresses: list[str] | None = None, interface_name: str | None = None,
                                 platform: str | None = None) -> dict | None:
        with self._lock, self._connect() as db:
            changed = db.execute(
                "UPDATE environment_assets SET name=?, asset_type=?, address=?, description=?, platform=? "
                "WHERE environment_id=? AND id=?",
                (name, asset_type, address, description, platform, environment_id, asset_id),
            )
            if not changed.rowcount:
                return None
            self._replace_asset_details(
                db, environment_id, asset_id, ip_addresses or ([address] if address else []), interface_name, platform,
            )
            row = db.execute("SELECT * FROM environment_assets WHERE environment_id=? AND id=?",
                             (environment_id, asset_id)).fetchone()
            return self._asset_details(db, environment_id, asset_id, row)


    def delete_environment_asset(self, environment_id: str, asset_id: str) -> str:
        with self._lock, self._connect() as db:
            if db.execute("SELECT 1 FROM environment_assets WHERE environment_id=? AND id=?",
                          (environment_id, asset_id)).fetchone() is None:
                return "not_found"
            drafts = db.execute("SELECT document_json FROM scenario_builder_drafts WHERE environment_id=?",
                                (environment_id,)).fetchall()
            for draft in drafts:
                document = json.loads(draft["document_json"])
                referenced = {document.get("entry_asset_id"), document.get("goal_asset_id")}
                for step in document.get("steps", []):
                    referenced.update((step.get("from_asset_id"), step.get("to_asset_id"), step.get("asset_id")))
                if asset_id in referenced:
                    return "in_use"
            db.execute("DELETE FROM environment_asset_links WHERE environment_id=? AND (from_asset_id=? OR to_asset_id=?)",
                       (environment_id, asset_id, asset_id))
            db.execute("DELETE FROM environment_asset_ip_addresses WHERE environment_id=? AND asset_id=?", (environment_id, asset_id))
            db.execute("DELETE FROM environment_asset_interfaces WHERE environment_id=? AND asset_id=?", (environment_id, asset_id))
            db.execute("DELETE FROM environment_assets WHERE environment_id=? AND id=?", (environment_id, asset_id))
        return "deleted"


    def add_environment_asset_link(self, environment_id: str, link_id: str, from_asset_id: str,
                                   to_asset_id: str, label: str) -> dict | None:
        with self._lock, self._connect() as db:
            try:
                db.execute(
                    "INSERT INTO environment_asset_links(environment_id,id,from_asset_id,to_asset_id,label,created_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (environment_id, link_id, from_asset_id, to_asset_id, label, self._now()),
                )
            except sqlite3.IntegrityError:
                return None
            row = db.execute("SELECT * FROM environment_asset_links WHERE environment_id=? AND id=?",
                             (environment_id, link_id)).fetchone()
        return dict(row)


    def list_environment_asset_links(self, environment_id: str) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM environment_asset_links WHERE environment_id=? ORDER BY created_at, rowid",
                              (environment_id,)).fetchall()
        return [dict(row) for row in rows]


    def update_environment_asset_link(self, environment_id: str, link_id: str, from_asset_id: str,
                                      to_asset_id: str, label: str) -> dict | None:
        with self._lock, self._connect() as db:
            changed = db.execute(
                "UPDATE environment_asset_links SET from_asset_id=?, to_asset_id=?, label=? WHERE environment_id=? AND id=?",
                (from_asset_id, to_asset_id, label, environment_id, link_id),
            )
            if not changed.rowcount:
                return None
            row = db.execute("SELECT * FROM environment_asset_links WHERE environment_id=? AND id=?",
                             (environment_id, link_id)).fetchone()
        return dict(row)


    def delete_environment_asset_link(self, environment_id: str, link_id: str) -> bool:
        with self._lock, self._connect() as db:
            deleted = db.execute("DELETE FROM environment_asset_links WHERE environment_id=? AND id=?",
                                 (environment_id, link_id))
        return bool(deleted.rowcount)


    @staticmethod
    def _environment(row) -> dict:
        data = dict(row)
        data["asset_type"] = canonical_environment_type(data["asset_type"])
        data["excluded_hosts"] = json.loads(data.pop("excluded_hosts_json", None) or "[]")
        data["tags"] = json.loads(data.pop("tags_json", None) or "[]")
        data["scope"] = json.loads(data.pop("scope_json", None) or "{}")
        data["approval"] = json.loads(data.pop("approval_json", None) or "{}")
        data["contacts"] = json.loads(data.pop("contacts_json", None) or "[]")
        data["stage"] = data.get("stage") or "lab"
        return data


    def add_environment(self, name: str, base_url: str, description: str | None = None, excluded_hosts: list[str] | None = None, tenant: str | None = None, asset_type: str = "web-app", tags: list[str] | None = None, stage: str = "lab") -> dict | None:
        """The new row, or None when the name is already registered."""
        now = self._now()
        with self._lock, self._connect() as db:
            try:
                db.execute("INSERT INTO registered_environments(name, base_url, description, excluded_hosts_json, tenant, asset_type, tags_json, stage, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (name, base_url, description, json.dumps(excluded_hosts or []), tenant, asset_type, json.dumps(tags or []), stage, now, now))
            except sqlite3.IntegrityError:
                return None
            row = db.execute("SELECT * FROM registered_environments WHERE name = ?", (name,)).fetchone()
        return self._environment(row)


    def get_environment(self, name: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM registered_environments WHERE name = ?", (name,)).fetchone()
        return self._environment(row) if row else None


    def update_environment(self, name: str, changes: dict) -> dict | None:
        """Change the given fields of a registered environment (lists and objects as they are); None when it is not registered."""
        columns = {"base_url": "base_url", "description": "description", "tenant": "tenant", "asset_type": "asset_type", "stage": "stage",
                   "excluded_hosts": "excluded_hosts_json", "tags": "tags_json", "scope": "scope_json", "approval": "approval_json", "contacts": "contacts_json"}
        assignments, values = [], []
        for key, value in changes.items():
            if key not in columns:
                continue
            assignments.append(f"{columns[key]} = ?")
            values.append(json.dumps(value, ensure_ascii=False) if key in {"excluded_hosts", "tags", "scope", "approval", "contacts"} else value)
        with self._lock, self._connect() as db:
            if db.execute("SELECT 1 FROM registered_environments WHERE name = ?", (name,)).fetchone() is None:
                return None
            if assignments:
                db.execute(f"UPDATE registered_environments SET {', '.join(assignments)}, updated_at = ? WHERE name = ?", (*values, self._now(), name))
        return self.get_environment(name)


    def list_environments(self) -> list[dict]:
        with self._lock, self._connect() as db:
            rows = db.execute("SELECT * FROM registered_environments ORDER BY created_at, rowid").fetchall()
        return [self._environment(row) for row in rows]


    def delete_environment(self, name: str) -> bool:
        with self._lock, self._connect() as db:
            deleted = db.execute("DELETE FROM registered_environments WHERE name = ?", (name,)).rowcount > 0
            if deleted:
                for table in ("environment_assets", "environment_asset_links", "environment_asset_interfaces", "environment_asset_ip_addresses", "environment_discovery_status"):
                    db.execute(f"DELETE FROM {table} WHERE environment_id = ?", (name,))
            return deleted

    # Patch times: when the customer says a target environment was patched. A person types the time; the console only splits
    # that environment's Runs into before and after it.

    def add_patch(self, patch_id: str, environment: str, applied_at: str, note: str | None = None, run_roles: dict[str, str] | None = None) -> dict:
        with self._lock, self._connect() as db:
            db.execute("INSERT INTO patch_events(patch_id, environment, applied_at, note, created_at) VALUES (?, ?, ?, ?, ?)",
                       (patch_id, environment, applied_at, note, self._now()))
            self._write_patch_runs(db, patch_id, run_roles or {})
            row = db.execute("SELECT * FROM patch_events WHERE patch_id = ?", (patch_id,)).fetchone()
        return {**dict(row), "run_roles": dict(run_roles or {})}

    # A patch counts the Runs that started after its time as "after" and the earlier ones as "before". A person can say otherwise for a Run:
    # it belongs on the other side, or it does not belong to this patch at all (`excluded`). Only those exceptions are kept, so Runs that start
    # later still join the "after" side by themselves.

    @staticmethod
    def _write_patch_runs(db, patch_id: str, run_roles: dict[str, str]) -> None:
        db.execute("DELETE FROM patch_runs WHERE patch_id = ?", (patch_id,))
        db.executemany("INSERT INTO patch_runs(patch_id, run_id, role) VALUES (?, ?, ?)", [(patch_id, run_id, role) for run_id, role in run_roles.items()])

    def update_patch(self, environment: str, patch_id: str, applied_at: str, note: str | None, run_roles: dict[str, str]) -> dict | None:
        """Replace everything a person sets on a patch: its time, its note and the Runs it counts differently. None if there is no such patch."""
        with self._lock, self._connect() as db:
            if db.execute("UPDATE patch_events SET applied_at = ?, note = ? WHERE patch_id = ? AND environment = ?", (applied_at, note, patch_id, environment)).rowcount == 0:
                return None
            self._write_patch_runs(db, patch_id, run_roles)
            row = db.execute("SELECT * FROM patch_events WHERE patch_id = ?", (patch_id,)).fetchone()
        return {**dict(row), "run_roles": dict(run_roles)}


    def list_patches(self, environment: str | None) -> list[dict]:
        """Newest patch time first; `None` is the patches of every environment together."""
        where, values = ("", ()) if environment is None else (" WHERE environment = ?", (environment,))
        with self._lock, self._connect() as db:
            rows = db.execute(f"SELECT * FROM patch_events{where} ORDER BY applied_at DESC, rowid DESC", values).fetchall()
            roles: dict[str, dict[str, str]] = {}
            for item in db.execute(f"SELECT patch_id, run_id, role FROM patch_runs WHERE patch_id IN (SELECT patch_id FROM patch_events{where})", values).fetchall():
                roles.setdefault(item["patch_id"], {})[item["run_id"]] = item["role"]
        return [{**dict(row), "run_roles": roles.get(row["patch_id"], {})} for row in rows]


    def delete_patch(self, environment: str, patch_id: str) -> bool:
        with self._lock, self._connect() as db:
            removed = db.execute("DELETE FROM patch_events WHERE patch_id = ? AND environment = ?", (patch_id, environment)).rowcount > 0
            if removed:
                db.execute("DELETE FROM patch_runs WHERE patch_id = ?", (patch_id,))
            return removed

