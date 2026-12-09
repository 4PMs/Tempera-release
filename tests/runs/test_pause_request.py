"""A pause click is accepted once, never refused for being early or repeated, and shown as "pausing" until the Run is paused."""
import json
import tempfile
import unittest
from pathlib import Path

from console.backend.runs.local_orchestrator import LocalOrchestrator


class _Alive:
    def poll(self):
        return None


class PauseRequestTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.orchestrator = LocalOrchestrator(base / "runs", base / "keys")
        self.root = base / "runs" / "r1"
        self.root.mkdir(parents=True)
        (self.root / "status.json").write_text(json.dumps({"state": "running"}), encoding="utf-8")
        self.orchestrator._jobs["r1"] = {"process": _Alive(), "root": self.root}

    def test_a_pause_before_the_agent_has_a_database_is_kept_not_refused(self):
        view = self.orchestrator.pause("r1")
        self.assertTrue(view["pausing"])
        self.assertFalse(view["paused"])

    def test_a_second_click_while_pausing_is_not_an_error(self):
        self.orchestrator.pause("r1")
        self.assertTrue(self.orchestrator.pause("r1")["pausing"])

    def test_an_ended_run_still_refuses(self):
        class Done:
            def poll(self):
                return 0
        self.orchestrator._jobs["r1"]["process"] = Done()
        with self.assertRaises(ValueError):
            self.orchestrator.pause("r1")


if __name__ == "__main__":
    unittest.main()
