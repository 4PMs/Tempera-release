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


class MeaningTest(unittest.TestCase):
    """Retrieval by meaning, with the embedding service stood in for."""

    def setUp(self):
        import httpx
        from backend.embeddings import Embedder

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.memory = ArchiveMemory(Path(self.tmp.name) / "m.db")
        self.memory.replace_agent_memory("run-a", "env", None, [_row(1, "credentials accepted at sign-in page"), _row(2, "server banner shows version")], [], "s", "t")
        axes = {"credentials": [1.0, 0.0], "login": [1.0, 0.1], "banner": [0.0, 1.0]}

        def handler(request):
            import json
            texts = json.loads(request.content)["input"]
            data = [{"index": i, "embedding": next((v for k, v in axes.items() if k in text), [0.1, 0.1])} for i, text in enumerate(texts)]
            return httpx.Response(200, json={"data": data})

        self.embedder = Embedder("http://x/v1", "m1", client=httpx.Client(transport=httpx.MockTransport(handler)))

    def test_a_question_finds_the_chunk_it_means_without_sharing_its_words(self):
        missing = self.memory.unembedded("env", "m1")
        self.memory.store_vectors("m1", dict(zip((m["id"] for m in missing), self.embedder.embed([m["title"] for m in missing]))))
        self.assertEqual(self.memory.unembedded("env", "m1"), [])
        found = self.memory.search("env", "login", 5, query_vector=self.embedder.embed(["login"])[0], model="m1")
        self.assertEqual([item["title"] for item in found], ["credentials accepted at sign-in page"])
        self.assertEqual(self.memory.search("env", "login", 5), [])  # by words alone it is not found

    def test_not_configured_means_not_used(self):
        from unittest import mock
        from backend.embeddings import Embedder
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(Embedder.from_env())


class LocalModelTest(unittest.TestCase):
    """The local multilingual-e5 model, when TEMPERA_EMBEDDING_DIR points at one; skipped otherwise."""

    def test_meaning_across_languages(self):
        import os
        directory = os.environ.get("TEMPERA_EMBEDDING_DIR")
        if not directory:
            self.skipTest("TEMPERA_EMBEDDING_DIR not set")
        from backend.embeddings import LocalEmbedder, cosine
        embedder = LocalEmbedder(directory)
        documents = embedder.embed(["credentials accepted at the sign-in page", "server banner reveals software version"])
        query = embedder.embed(["로그인 계정"], "query")[0]
        self.assertGreater(cosine(query, documents[0]), cosine(query, documents[1]))
        self.assertGreaterEqual(cosine(query, documents[0]), embedder.min_similarity)
