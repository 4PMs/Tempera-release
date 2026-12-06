"""Finding semantic verification when the evidence gates PASS, on a finished run and a sealed independent Gateway export.

The run is real (scripted planner, local throw-away target); the Gateway export is built by the test from what the run
actually captured, in the format the Gateway seals (manifest with hashes, read access, a non-agent observer). The semantic
model is scripted. Shadow only: nothing here may change a Finding's stored status."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from tempera.agent.run_usage import BudgetedProvider, MeteredProvider, UsageLog
from tempera.evidence.store import EvidenceStore
from tempera.db.tasks import TaskStore
from tempera.verification.post_run import verify_run_with_gateway
from tests.verification.test_persisted_verification_and_shadow import Reporter, _Quiet


class NoClaimReporter(Reporter):
    claim = False          # a finding the rules cannot judge from a claim: they end INCONCLUSIVE


class Semantic:
    def __init__(self, answer):
        self.answer, self.calls = answer, 0

    def generate(self, **kw):
        self.calls += 1
        return SimpleNamespace(content=json.dumps(self.answer), usage={"prompt_tokens": 40, "completion_tokens": 10})


class GatedSemantic(_Quiet):
    def finished_run(self):
        holder = {}

        def model(base):
            holder["p"] = NoClaimReporter(base)
            return holder["p"]
        result = self.scenario(None, extra={"verification": {"mode": "shadow"}}, model=model)
        self.assertNotIn("crash", result, result.get("crash"))
        return Path(result["run_dir"])

    def seal(self, run_dir, *, observer="gateway-01", run_id=None, tamper=False):
        with closing(sqlite3.connect(run_dir / "tasks.sqlite3")) as db:
            db.row_factory = sqlite3.Row
            capture = db.execute("SELECT * FROM traffic_captures ORDER BY id DESC LIMIT 1").fetchone()
            node = db.execute("SELECT text FROM nodes WHERE id=?", (capture["intent_id"],)).fetchone()
        export = Path(tempfile.mkdtemp(dir=self.root))
        event = {"event_id": "gw-1", "run_id": run_id or run_dir.name, "action_id": capture["action_id"],
                 "method": "GET", "url": json.loads(node["text"])["url"], "status_code": capture["status_code"],
                 "source": "remote-gateway", "independent": True, "observed_by": observer,
                 "response_sha256": capture["response_sha256"]}
        events = export / "events.jsonl"
        events.write_text(json.dumps(event) + "\n", encoding="utf-8")
        manifest = {"run_id": run_id or run_dir.name, "source": "remote-gateway", "independent": True,
                    "access": {"read": True}, "event_count": 1, "session_state": "stopped",
                    "files": [{"path": "events.jsonl", "sha256": hashlib.sha256(events.read_bytes()).hexdigest(),
                               "bytes": events.stat().st_size}]}
        (export / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        if tamper:
            events.write_text(events.read_text() + "\n", encoding="utf-8")
        return export, capture["response_sha256"]

    def quote(self, run_dir, digest):
        evidence = EvidenceStore(run_dir / "evidence", TaskStore(run_dir / "tasks.sqlite3", readonly=True))
        return evidence.read(digest).decode("utf-8", "replace")[:12]

    def status_of_finding(self, run_dir):
        with closing(sqlite3.connect(run_dir / "tasks.sqlite3")) as db:
            return db.execute("SELECT status FROM finding_records").fetchone()[0]

    def test_all_gates_pass_then_the_semantic_stage_decides_within_the_shared_budget(self):
        run_dir = self.finished_run()
        before = json.loads((run_dir / "verification-shadow.json").read_text(encoding="utf-8"))
        self.assertEqual(before["results"][0]["verdict"]["verdict"], "inconclusive")      # the rules alone cannot decide
        export, digest = self.seal(run_dir)
        model = Semantic({"decision": "supports", "sufficiency": "sufficient", "rationale": "page shows the metrics",
                          "quote": self.quote(run_dir, digest)})
        log = UsageLog(budget=50000)
        provider = MeteredProvider(BudgetedProvider(model, log), log, "verification")
        document = verify_run_with_gateway(run_dir, export, provider=provider)
        row = document["results"][0]["verdict"]
        self.assertEqual((row["verdict"], row["rule_id"]), ("verified", "semantic.sufficient_grounded.v1"))
        self.assertEqual(row["evidence_provenance"], "independent_confirmed")
        self.assertEqual(row["evidence_integrity"], "valid")
        self.assertEqual(row["evidence_correlation"], "matched")
        self.assertTrue(any("semantic stage" in reason for reason in row["reasons"]))      # the basis is recorded
        self.assertEqual((document["metrics"]["llm_calls"], model.calls), (1, 1))
        self.assertEqual([c["agent"] for c in log.calls], ["verification"])                # metered under its own role
        self.assertEqual(log.budget_state()["used"], 50)                                     # charged to the shared budget
        self.assertEqual(self.status_of_finding(run_dir), "confirmed")                       # a verdict is not a status change
        self.assertEqual(json.loads((run_dir / "verification-shadow.json").read_text(encoding="utf-8")), before)

    def test_a_model_that_is_unsure_or_unsupportive_never_upgrades_the_finding(self):
        run_dir = self.finished_run()
        export, digest = self.seal(run_dir)
        for answer in ({"decision": "supports", "sufficiency": "insufficient", "rationale": "x",
                        "quote": self.quote(run_dir, digest)},
                       {"decision": "supports", "sufficiency": "sufficient", "rationale": "x", "quote": "text not in body"},
                       {"decision": "unclear", "sufficiency": "insufficient", "rationale": "x", "quote": ""}):
            document = verify_run_with_gateway(run_dir, export, provider=Semantic(answer))
            self.assertEqual(document["results"][0]["verdict"]["verdict"], "inconclusive", answer)

    def test_failed_gates_never_reach_the_model(self):
        cases = {"altered export": dict(tamper=True), "agent-side observer": dict(observer="local-agent-transport"),
                 "export sealed for another run": dict(run_id="some-other-run")}
        for name, options in cases.items():
            run_dir = self.finished_run()
            export, _ = self.seal(run_dir, **options)
            model = Semantic({"decision": "supports", "sufficiency": "sufficient", "rationale": "x", "quote": "xxx"})
            document = verify_run_with_gateway(run_dir, export, provider=model)
            self.assertEqual((model.calls, document["metrics"]["llm_calls"]), (0, 0), name)
            self.assertEqual(document["results"][0]["verdict"]["verdict"], "inconclusive", name)
            self.assertEqual(self.status_of_finding(run_dir), "confirmed", name)

    def test_without_a_provider_the_post_run_result_is_unchanged(self):
        run_dir = self.finished_run()
        export, _ = self.seal(run_dir)
        document = verify_run_with_gateway(run_dir, export)
        self.assertNotIn("llm_calls", document["metrics"])


if __name__ == "__main__":
    unittest.main()
