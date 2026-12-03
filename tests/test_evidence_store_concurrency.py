"""Two workers observing the same response body write the same content-addressed blob at the same time.

On Windows an unguarded os.replace/read of that blob raised PermissionError, so one worker's observation was lost as
filter_capture_failed (the intermittent ThreeAgents failures: /metrics and /fixtures/probe return identical bodies).
"""
import tempfile
import threading
import unittest
from pathlib import Path

from tempera.agent.action_boundary import ActionOutcome
from tempera.db.tasks import TaskStore
from tempera.evidence.store import EvidenceStore

BODY = b"# TYPE up gauge\nup 1\n"


class EvidenceStoreConcurrency(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def store(self):
        return EvidenceStore(self.dir / "evidence", TaskStore(self.dir / "t.db"))

    def test_identical_bodies_written_concurrently_are_all_stored(self):
        for round_ in range(60):
            store = EvidenceStore(self.dir / f"evidence-{round_}", TaskStore(self.dir / f"t-{round_}.db"))
            barrier, errors, digests = threading.Barrier(4), [], []

            def put():
                barrier.wait()
                try:
                    digests.append(store.put_response(ActionOutcome("filtered", "allow", 200, BODY)))
                except Exception as exc:  # noqa: BLE001 - the assertion below reports it
                    errors.append(repr(exc))

            threads = [threading.Thread(target=put) for _ in range(4)]
            [t.start() for t in threads]
            [t.join() for t in threads]
            self.assertEqual(errors, [], f"round {round_}")
            self.assertEqual(len(set(digests)), 1)
            self.assertEqual(store.read(digests[0]), BODY)

    def test_a_tampered_existing_blob_is_still_rejected(self):
        store = self.store()
        digest = store.put_response(ActionOutcome("filtered", "allow", 200, BODY))
        store._path(digest).write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "integrity"):
            store.put_response(ActionOutcome("filtered", "allow", 200, BODY))


if __name__ == "__main__":
    unittest.main()
