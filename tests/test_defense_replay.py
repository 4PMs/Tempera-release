import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError

from console.contracts.defense_replay import ReplayInput
from tempera_gateway import defense_history as history


class OfflineReplayTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.exports = Path(directory.name)
        self.run_id = str(uuid4())
        self.body = ReplayInput(rule=json.dumps({"version": 1, "all": [
            {"field": "level", "op": "eq", "value": "경고"}]}, ensure_ascii=False),
            target_logs='{"level":"경고"}\r\n', control_logs='[{"level":"정보"}]')

    def test_worker_input_receipt_and_retry(self):
        receipt = history.execute(self.exports, self.run_id, self.body)
        self.assertEqual(receipt["status"], "completed", receipt)
        self.assertEqual(receipt["exit_code"], 0)
        self.assertEqual(receipt["result"]["evaluation"]["verdict"], "pass")
        self.assertEqual(receipt["inputs"], receipt["result"]["sources"])
        self.assertEqual(receipt["inputs"]["target_logs"]["sha256"],
                         hashlib.sha256(self.body.target_logs.encode()).hexdigest())
        self.assertEqual(history.execute(self.exports, self.run_id, self.body), receipt)
        different = self.body.model_copy(update={"target_logs": "[]"})
        with self.assertRaises(HTTPException) as error:
            history.execute(self.exports, self.run_id, different)
        self.assertEqual(error.exception.status_code, 409)
        history.recover(self.exports)
        self.assertEqual(history.receipt(self.exports, self.run_id), receipt)
        self.assertEqual([item["run_id"] for item in history.recent(self.exports)], [self.run_id])

    def test_rejection_and_interruption(self):
        invalid = self.body.model_copy(update={"rule": "{}"})
        receipt = history.execute(self.exports, self.run_id, invalid)
        self.assertEqual((receipt["status"], receipt["exit_code"]), ("rejected", 2))
        with history.database(self.exports) as db:
            db.execute("INSERT INTO replays (run_id, started_at, inputs, status) VALUES (?,?,?,?)",
                       ("unfinished", history.now(), "{}", "running"))
        history.recover(self.exports)
        self.assertEqual(history.receipt(self.exports, "unfinished")["status"], "interrupted")
        with self.assertRaises(ValidationError):
            ReplayInput(**self.body.model_dump(), workspace="user-selected")
