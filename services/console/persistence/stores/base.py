import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .. import db as sqlite_db
from .. import audit as audit_log
from .. import schema


class StoreBase:

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize()


    @contextmanager
    def _connect(self):
        connection = sqlite_db.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()


    def _initialize(self):
        with self._connect() as db:
            schema.initialize(db)


    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

