"""A Run still "running" when the Console restarts must release its Gateway Controller
session, not just its own local status: the Controller's session row survives the restart
and keeps counting toward max_active_sessions (1 by default) until something finalizes it."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from console.backend.runs import local_orchestrator
from console.backend.runs.local_orchestrator import LocalOrchestrator

RUN = "ab" * 16


class OrphanReleasesGatewaySession(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "runs" / RUN
        self.root.mkdir(parents=True)
        (self.root / "status.json").write_text(
            json.dumps({"run_id": RUN, "state": "running", "started_at": "2026-01-01T00:00:00Z"}),
            encoding="utf-8",
        )

    def _build_with_fake_client(self):
        client = mock.Mock()
        client.finalize = mock.Mock()
        client.close = mock.Mock()
        with mock.patch.object(local_orchestrator.GatewayControllerClient, "from_environment", return_value=client):
            orchestrator = LocalOrchestrator(self.base / "runs", self.base / "keys")
        return orchestrator, client

    def test_an_orphaned_run_finalizes_its_gateway_session_on_restart(self):
        orchestrator, client = self._build_with_fake_client()
        client.finalize.assert_called_once_with(RUN)
        client.close.assert_called_once()
        state = json.loads((self.root / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(state["state"], "failed")
        self.assertEqual(state["termination"], {"reason": "interrupted"})

    def test_a_failed_finalize_does_not_block_the_console_from_starting(self):
        client = mock.Mock()
        client.finalize = mock.Mock(side_effect=RuntimeError("no such session"))
        client.close = mock.Mock()
        with mock.patch.object(local_orchestrator.GatewayControllerClient, "from_environment", return_value=client):
            LocalOrchestrator(self.base / "runs", self.base / "keys")  # must not raise
        client.close.assert_called_once()  # cleaned up even though finalize failed

    def test_no_configured_gateway_controller_is_still_safe(self):
        with mock.patch.object(local_orchestrator.GatewayControllerClient, "from_environment", return_value=None):
            LocalOrchestrator(self.base / "runs", self.base / "keys")  # must not raise
        state = json.loads((self.root / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(state["state"], "failed")


if __name__ == "__main__":
    unittest.main()
