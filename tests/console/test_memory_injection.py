import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "console"))

from backend.archive_memory import ArchiveMemory  # noqa: E402


def _row(node_id, title):
    return {"node_id": node_id, "kind": "fact", "title": title, "body": title}


class MemoryInjectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.memory = ArchiveMemory(Path(self.tmp.name) / "m.db")
        self.memory.replace_agent_memory("run-a", "env", None, [_row(1, "admin login at /wp-login"), _row(2, "xmlrpc enabled")], [], "s", "2026-01-01")
        self.memory.replace_agent_memory("run-b", "env", None, [_row(1, "own fact")], [], "s", "2026-01-02")

    def test_search_skips_the_run_asking(self):
        found = self.memory.search("env", "", 10, exclude_run="run-b")
        self.assertEqual({item["run_id"] for item in found}, {"run-a"})

    def test_injection_is_recorded_per_run_and_replaced(self):
        found = self.memory.search("env", "", 10, exclude_run="run-b")
        self.memory.record_injection("run-b", "env", "login", [i["id"] for i in found], 40, "t1")
        record = self.memory.injected_into("run-b")
        self.assertEqual((len(record["chunks"]), record["query"], record["prompt_chars"]), (2, "login", 40))
        chunk = found[0]["id"]
        self.assertEqual([r["run_id"] for r in self.memory.received_by(chunk)], ["run-b"])
        self.memory.record_injection("run-b", "env", "", [chunk], 10, "t2")
        self.assertEqual(len(self.memory.injected_into("run-b")["chunks"]), 1)
        self.assertIsNone(self.memory.injected_into("run-a"))

    def test_deleting_a_chunk_drops_its_record(self):
        found = self.memory.search("env", "", 10, exclude_run="run-b")
        self.memory.record_injection("run-b", "env", "", [i["id"] for i in found], 40, "t1")
        self.memory.delete_chunk(found[0]["id"])
        self.assertEqual(len(self.memory.injected_into("run-b")["chunks"]), 1)


if __name__ == "__main__":
    unittest.main()
