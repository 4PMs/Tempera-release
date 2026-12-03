import sqlite3
import tempfile
from pathlib import Path
from unittest import TestCase

from console.backend.persistence import schema


class ConsolePhase36Migration(TestCase):
    def test_retest_finding_columns_migrate_idempotently_and_preserve_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legacy.sqlite"
            db = sqlite3.connect(db_path)
            db.row_factory = sqlite3.Row
            db.executescript("""
                CREATE TABLE remediations (
                    remediation_id TEXT PRIMARY KEY, baseline_run_id TEXT NOT NULL,
                    kind TEXT NOT NULL, scope TEXT NOT NULL, title TEXT NOT NULL,
                    description TEXT, techniques_json TEXT NOT NULL, applied_at TEXT, created_at TEXT NOT NULL
                );
                CREATE TABLE retests (
                    retest_id TEXT PRIMARY KEY, remediation_id TEXT NOT NULL,
                    retest_run_id TEXT NOT NULL, created_at TEXT NOT NULL
                );
                INSERT INTO remediations VALUES ('rem-legacy','run-a','applied','target_fix','Legacy',NULL,'[]',NULL,'2026-12-03T00:00:00Z');
                INSERT INTO retests VALUES ('rt-legacy','rem-legacy','run-b','2026-12-03T00:00:00Z');
            """)
            schema.initialize(db)
            schema.initialize(db)
            self.assertEqual(db.execute("SELECT baseline_run_id FROM remediations WHERE remediation_id='rem-legacy'").fetchone()[0], "run-a")
            self.assertEqual(db.execute("SELECT retest_run_id FROM retests WHERE retest_id='rt-legacy'").fetchone()[0], "run-b")
            self.assertIn("original_finding_id", {row[1] for row in db.execute("PRAGMA table_info(remediations)")})
            self.assertIn("retest_finding_id", {row[1] for row in db.execute("PRAGMA table_info(retests)")})
            db.close()
