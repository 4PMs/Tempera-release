"""What an agent recorded in its own task graph reaches the Run memory: cleaned, with how it came to be known."""

import json
import sqlite3

from tests.console.test_draft_target_from_message import BODY, console

SHA = "a" * 64


def _agent_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE nodes (id INTEGER PRIMARY KEY, kind TEXT, state TEXT, text TEXT);
        CREATE TABLE edges (source INTEGER, relation TEXT, target INTEGER);
        CREATE TABLE finding_records (id INTEGER PRIMARY KEY, node_id INTEGER, name TEXT, severity TEXT, summary TEXT, cwe_id TEXT);
        CREATE TABLE finding_evidence (finding_id INTEGER, sha256 TEXT, role TEXT, position INTEGER);
    """)
    db.executemany("INSERT INTO nodes VALUES(?,?,?,?)", [
        (1, "goal", "origin", "HTTP assessment of http://t"),
        (2, "intent", "done", "Check whether the login page is reachable"),
        (3, "fact", "confirmed", f"Observed GET http://t/login returned HTTP 200; filtered evidence sha256={SHA}; response metadata digest={'b' * 64}"),
        (4, "fact", "confirmed", "Observed artifact diagnostic-3.json page offset=0 sha256=" + "c" * 64),
        (5, "fact", "confirmed", f"Observed GET http://t/login returned HTTP 200; filtered evidence sha256={'d' * 64}"),
        (6, "fact", "claimed", "The admin panel is probably exposed"),
    ])
    db.executemany("INSERT INTO edges VALUES(?,?,?)", [(2, "yields", 3), (2, "yields", 4), (2, "yields", 5), (2, "yields", 6)])
    db.commit()
    db.close()


def _seeded(monkeypatch, tmp_path):
    module, client = console(monkeypatch, tmp_path)
    assert client.post("/api/environments", json={"name": "env1", "base_url": "http://t"}).status_code in (200, 201)
    run_id = client.post("/api/runs/draft", json=BODY).json()["run_id"]
    root = module.directory(run_id)
    config = json.loads((root / "config.json").read_text(encoding="utf-8"))
    config["environment"] = "env1"
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    _agent_db(root / "agent" / "runs" / "x" / "tasks.sqlite3")
    return module, client, run_id


def test_agent_facts_become_clean_chunks_with_a_source(monkeypatch, tmp_path):
    module, client, run_id = _seeded(monkeypatch, tmp_path)

    chunks = client.get("/api/memory/findings", params={"environment": "env1"}).json()["findings"]
    titles = [c["title"] for c in chunks]
    assert titles == ["Observed GET http://t/login returned HTTP 200", "The admin panel is probably exposed"], titles
    by_title = {c["title"]: c for c in chunks}
    login = next(c for c in chunks if "login" in c["title"])
    assert "sha256" not in login["body"] and "digest" not in login["body"]
    assert login["verification"] == "verified" and login["source"]["request"] == "GET http://t/login"
    assert login["source"]["step"] == "Check whether the login page is reachable"
    assert {e["sha256"] for e in login["source"]["evidence"]} == {SHA, "b" * 64}
    assert by_title["The admin panel is probably exposed"]["verification"] == "inferred"
    assert client.get(f"/api/memory/provenance/{run_id}").json()["run"]["run_id"] == run_id


def test_an_unreachable_embedding_service_falls_back_to_words(monkeypatch, tmp_path):
    monkeypatch.setenv("TEMPERA_EMBEDDING_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("TEMPERA_EMBEDDING_MODEL", "m1")
    module, client, run_id = _seeded(monkeypatch, tmp_path)
    assert client.get("/api/memory/embedding", params={"environment": "env1"}).json()["enabled"] is True
    found = client.get("/api/memory/context", params={"environment": "env1", "query": "admin panel"}).json()
    assert [f["title"] for f in found["findings"]] == ["The admin panel is probably exposed"]
