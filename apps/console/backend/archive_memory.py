from __future__ import annotations
import hashlib
import re
import json
import math
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from .persistence import db as sqlite_db
from .embeddings import cosine, pack, unpack

def duplicate_key(item: dict) -> tuple[str, str]:
    """Two chunks are the same finding when they are the same weakness under the same name: Runs of one scenario each produce one."""
    return ((item.get("cwe_id") or "").strip().upper(), (item.get("title") or "").strip().lower())

class ArchiveMemory:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init()

    def _connect(self):
        conn = sqlite_db.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _connection(self):
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init(self):
        with self._connection() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS finding_memories (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id     TEXT NOT NULL,
                    environment TEXT NOT NULL,
                    scenario   TEXT,
                    severity   TEXT,
                    cwe_id     TEXT,
                    owasp_id   TEXT,
                    owasp_name TEXT,
                    owasp_rank INTEGER,
                    technique_id TEXT,
                    title      TEXT NOT NULL,
                    body       TEXT NOT NULL,
                    memory_kind TEXT NOT NULL DEFAULT 'finding',
                    category   TEXT,
                    rationale  TEXT,
                    enabled    INTEGER NOT NULL DEFAULT 1,
                    indexed_at TEXT NOT NULL
                )
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(finding_memories)").fetchall()}
            if "enabled" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")
            if "owasp_id" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN owasp_id TEXT")
            if "owasp_name" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN owasp_name TEXT")
            if "owasp_rank" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN owasp_rank INTEGER")
            if "embed_tag" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN embed_tag TEXT")  # NULL: made before the kind was written down, always the hash one
            if "memory_kind" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN memory_kind TEXT NOT NULL DEFAULT 'finding'")
            if "category" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN category TEXT")
            if "rationale" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN rationale TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS fm_env ON finding_memories(environment)")
            db.execute("CREATE INDEX IF NOT EXISTS fm_run ON finding_memories(run_id)")
            db.execute("""
                CREATE TABLE IF NOT EXISTS run_provenance (
                    run_id      TEXT PRIMARY KEY,
                    environment TEXT NOT NULL,
                    scenario    TEXT,
                    payload_json TEXT NOT NULL,
                    indexed_at  TEXT NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS rp_env ON run_provenance(environment)")
            if "embedding" in columns:
                db.execute("ALTER TABLE finding_memories DROP COLUMN embedding")  # never filled: retrieval is by words, not vectors
            if "verification" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN verification TEXT")  # 'verified' | 'inferred' for what the agent wrote itself, empty for the rest
            if "source_json" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN source_json TEXT")  # how the agent came to know it: the step that yielded it, the request, the evidence
            if "agent_node" not in columns:
                db.execute("ALTER TABLE finding_memories ADD COLUMN agent_node INTEGER")  # the node of the agent's own graph this row was written from
            db.execute("""CREATE TABLE IF NOT EXISTS agent_memory_links (
                run_id TEXT NOT NULL, src INTEGER NOT NULL, relation TEXT NOT NULL, dst INTEGER NOT NULL,
                PRIMARY KEY(run_id, src, relation, dst))""")
            db.execute("""CREATE TABLE IF NOT EXISTS agent_memory_sync (
                run_id TEXT PRIMARY KEY, signature TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS chunk_vectors (
                chunk_id INTEGER NOT NULL, model TEXT NOT NULL, vector BLOB NOT NULL, PRIMARY KEY(chunk_id, model))""")
            db.execute("""CREATE TABLE IF NOT EXISTS memory_injections (
                run_id TEXT NOT NULL, chunk_id INTEGER NOT NULL, injected_at TEXT NOT NULL,
                PRIMARY KEY(run_id, chunk_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS memory_injection_meta (
                run_id TEXT PRIMARY KEY, environment TEXT NOT NULL, query TEXT NOT NULL, prompt_chars INTEGER NOT NULL, injected_at TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS archive_selections (
                run_id TEXT PRIMARY KEY, environment TEXT NOT NULL, selected_at TEXT NOT NULL)""")

    def selected(self, environment):
        with self._connection() as db:
            return {r["run_id"]: r["selected_at"] for r in db.execute(
                "SELECT run_id, selected_at FROM archive_selections WHERE environment=?", (environment,))}

    def select_recorded_result(self, environment, run, reviewed_at):
        """Store a disabled archive index entry referring to the observed Run result."""
        with self._connection() as db:
            inserted = db.execute("INSERT OR IGNORE INTO archive_selections VALUES(?,?,?)",
                                  (run["run_id"], environment, reviewed_at)).rowcount
            if not inserted:
                return False
            result = (run.get("assessment") or {}).get("conclusion") or run["status"]
            db.execute("""INSERT INTO finding_memories
                (run_id,environment,scenario,title,body,memory_kind,category,rationale,enabled,indexed_at)
                VALUES(?,?,?,?,?,'run_memory','observation',?,0,?)""",
                (run["run_id"], environment, run.get("scenario"), f"보관 결과 · {run.get('scenario') or run['run_id']}",
                 f"Run {run['run_id']} · 기록 상태 {run['status']} · 기록된 결과 {result}",
                 "완료된 보관 Run의 결과를 참조하는 로컬 색인입니다.", reviewed_at))
            return True

    def synced(self, run_id: str, signature: str) -> bool:
        with self._connection() as db:
            row = db.execute("SELECT signature FROM agent_memory_sync WHERE run_id=?", (run_id,)).fetchone()
            return bool(row) and row["signature"] == signature

    def replace_agent_memory(self, run_id: str, environment: str, scenario: str | None, rows: list[dict], links: list[tuple], signature: str, now: str) -> None:
        """What the agent itself kept while it explored this Run: the facts it established and the findings it raised, with how they led to one another.
        Written again whenever the agent's record changes, so a Run in progress shows what it has learned so far."""
        with self._connection() as db:
            db.execute("DELETE FROM finding_memories WHERE run_id=? AND category IN ('agent_fact','agent_finding')", (run_id,))
            db.execute("DELETE FROM agent_memory_links WHERE run_id=?", (run_id,))
            for row in rows:
                finding = row["kind"] == "finding"
                db.execute("""INSERT INTO finding_memories
                    (run_id,environment,scenario,severity,cwe_id,title,body,memory_kind,category,rationale,enabled,indexed_at,agent_node,verification,source_json)
                    VALUES(?,?,?,?,?,?,?,?,?,?,1,?,?,?,?)""",
                    (run_id, environment, scenario, row.get("severity"), row.get("cwe_id"), row["title"], row["body"],
                     "finding" if finding else "fact", "agent_finding" if finding else "agent_fact",
                     "에이전트가 점검하며 확인한 내용입니다.", now, row["node_id"], row.get("verification"),
                     json.dumps(row["source"], ensure_ascii=False) if row.get("source") else None))
            for source, relation, target in links:
                db.execute("INSERT OR IGNORE INTO agent_memory_links VALUES(?,?,?,?)", (run_id, source, relation, target))
            db.execute("INSERT INTO agent_memory_sync VALUES(?,?) ON CONFLICT(run_id) DO UPDATE SET signature=excluded.signature", (run_id, signature))

    def unembedded(self, environment: str, model: str) -> list[dict]:
        """Chunks of an environment that have no vector from this model yet."""
        with self._connection() as db:
            return [dict(r) for r in db.execute(
                "SELECT m.id, m.title, m.body FROM finding_memories m LEFT JOIN chunk_vectors v ON v.chunk_id=m.id AND v.model=? "
                "WHERE m.environment=? AND v.chunk_id IS NULL AND m.enabled=1", (model, environment))]

    def store_vectors(self, model: str, vectors: dict[int, list[float]]) -> None:
        with self._connection() as db:
            for chunk_id, vector in vectors.items():
                db.execute("INSERT OR REPLACE INTO chunk_vectors VALUES(?,?,?)", (chunk_id, model, pack(vector)))

    def embedded_count(self, environment: str, model: str) -> tuple[int, int]:
        with self._connection() as db:
            total = db.execute("SELECT COUNT(*) FROM finding_memories WHERE environment=?", (environment,)).fetchone()[0]
            done = db.execute("SELECT COUNT(*) FROM chunk_vectors v JOIN finding_memories m ON m.id=v.chunk_id WHERE m.environment=? AND v.model=?", (environment, model)).fetchone()[0]
        return done, total

    def _vectors(self, environment: str, model: str) -> dict[int, list[float]]:
        with self._connection() as db:
            return {r["chunk_id"]: unpack(r["vector"]) for r in db.execute(
                "SELECT v.chunk_id, v.vector FROM chunk_vectors v JOIN finding_memories m ON m.id=v.chunk_id WHERE m.environment=? AND v.model=?", (environment, model))}

    def record_injection(self, run_id: str, environment: str, query: str, chunk_ids: list[int], prompt_chars: int, now: str) -> None:
        """Which chunks went into this Run's instruction. A Run that is given an instruction again replaces what it was given before."""
        with self._connection() as db:
            db.execute("DELETE FROM memory_injections WHERE run_id=?", (run_id,))
            db.execute("INSERT INTO memory_injection_meta VALUES(?,?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET environment=excluded.environment, "
                       "query=excluded.query, prompt_chars=excluded.prompt_chars, injected_at=excluded.injected_at", (run_id, environment, query, prompt_chars, now))
            for chunk_id in chunk_ids:
                db.execute("INSERT OR IGNORE INTO memory_injections VALUES(?,?,?)", (run_id, chunk_id, now))

    def injected_into(self, run_id: str) -> dict | None:
        """What this Run was handed when it started: when, for which question, and the chunks."""
        with self._connection() as db:
            meta = db.execute("SELECT * FROM memory_injection_meta WHERE run_id=?", (run_id,)).fetchone()
            if not meta:
                return None
            chunks = [dict(r) for r in db.execute(
                "SELECT m.id, m.run_id, m.title, m.severity, m.cwe_id FROM memory_injections i JOIN finding_memories m ON m.id=i.chunk_id "
                "WHERE i.run_id=? ORDER BY m.id", (run_id,))]
        return {**dict(meta), "chunks": chunks}

    def received_by(self, chunk_id: int) -> list[dict]:
        with self._connection() as db:
            return [dict(r) for r in db.execute(
                "SELECT i.run_id, g.environment, g.query, g.prompt_chars, i.injected_at FROM memory_injections i "
                "JOIN memory_injection_meta g ON g.run_id=i.run_id WHERE i.chunk_id=? ORDER BY i.injected_at DESC", (chunk_id,))]

    def set_chunk_enabled(self, chunk_id: int, enabled: bool) -> bool:
        with self._connection() as db:
            return db.execute("UPDATE finding_memories SET enabled=? WHERE id=?", (int(enabled), chunk_id)).rowcount > 0

    def delete_chunk(self, chunk_id: int) -> int:
        with self._connection() as db:
            db.execute("DELETE FROM memory_injections WHERE chunk_id=?", (chunk_id,))
            db.execute("DELETE FROM chunk_vectors WHERE chunk_id=?", (chunk_id,))
            return db.execute("DELETE FROM finding_memories WHERE id=?", (chunk_id,)).rowcount

    def delete_run(self, run_id: str) -> int:
        """Take a Run out of the memory. It stays out until it is indexed again on purpose."""
        with self._connection() as db:
            removed = db.execute("DELETE FROM finding_memories WHERE run_id=?", (run_id,)).rowcount
            db.execute("DELETE FROM agent_memory_links WHERE run_id=?", (run_id,))
            db.execute("DELETE FROM memory_injections WHERE chunk_id NOT IN (SELECT id FROM finding_memories)")
            db.execute("DELETE FROM chunk_vectors WHERE chunk_id NOT IN (SELECT id FROM finding_memories)")
            db.execute("INSERT INTO agent_memory_sync VALUES(?,?) ON CONFLICT(run_id) DO UPDATE SET signature=excluded.signature", (run_id, "removed"))
            return removed

    def forget_sync(self, run_id: str) -> None:
        with self._connection() as db:
            db.execute("DELETE FROM agent_memory_sync WHERE run_id=?", (run_id,))

    def removed(self, run_id: str) -> bool:
        return self.synced(run_id, "removed")

    def search(self, environment: str, query: str = "", limit: int = 8, exclude_run: str | None = None,
               query_vector: list[float] | None = None, model: str | None = None, min_similarity: float = 0.3) -> list[dict]:
        """The chunks of an environment that bear on a question, best first. Words the question shares with a chunk's title count three times
        those in its body; with no question, the most serious and most recent come first. With a vector for the question, a chunk that has
        one also counts by meaning (cosine, at least `min_similarity`), and the shared words only break ties. Chunks switched off are never returned."""
        if query_vector and model:
            vectors = self._vectors(environment, model)
            words = {w for w in re.findall(r"[0-9A-Za-z가-힣_.-]{2,}", query.lower())}
            scored = []
            for item in self.all_findings(environment, 2000):
                if not item.get("enabled", 1) or item.get("run_id") == exclude_run:
                    continue
                meaning = cosine(query_vector, vectors[item["id"]]) if item["id"] in vectors else 0.0
                title, body = str(item.get("title") or "").lower(), str(item.get("body") or "").lower()
                shared = sum(3 * title.count(w) + body.count(w) for w in words)
                if meaning < min_similarity and not shared:
                    continue
                scored.append(({**item, "score": round(meaning + 0.02 * min(shared, 10), 4)}, str(item.get("indexed_at") or "")))
            scored.sort(key=lambda row: (-row[0]["score"], row[1]))
            return [row[0] for row in scored[:limit]]
        words = {w for w in re.findall(r"[0-9A-Za-z가-힣_.-]{2,}", query.lower())}
        rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        scored = []
        for item in self.all_findings(environment, 2000):
            if not item.get("enabled", 1) or item.get("run_id") == exclude_run:
                continue
            title, body = str(item.get("title") or "").lower(), str(item.get("body") or "").lower()
            score = sum(3 * title.count(w) + body.count(w) for w in words)
            if words and not score:
                continue
            scored.append(({**item, "score": float(score)}, -score, rank.get(str(item.get("severity") or "").lower(), 4), str(item.get("indexed_at") or "")))
        scored.sort(key=(lambda row: (row[1], row[2], row[3])) if words else (lambda row: (row[2], row[3])))
        return [row[0] for row in scored[:limit]]

    def agent_links(self, environment: str) -> list[dict]:
        with self._connection() as db:
            return [dict(r) for r in db.execute(
                "SELECT l.run_id, l.src, l.relation, l.dst FROM agent_memory_links l "
                "WHERE l.run_id IN (SELECT DISTINCT run_id FROM finding_memories WHERE environment=?)", (environment,))]

    def stats(self) -> list[dict]:
        with self._connection() as db:
            rows = db.execute("""
                SELECT environment,
                       COUNT(*) AS total_findings,
                       COUNT(DISTINCT run_id) AS indexed_runs,
                       SUM(CASE WHEN enabled = 1 THEN 1 ELSE 0 END) AS enabled_findings,
                       MAX(indexed_at) AS last_indexed
                FROM finding_memories
                GROUP BY environment
                ORDER BY last_indexed DESC
            """).fetchall()
        return [dict(row) for row in rows]

    def total(self) -> int:
        with self._connection() as db:
            return db.execute("SELECT COUNT(*) AS n FROM finding_memories").fetchone()["n"]

    def documents(self, environment: str, limit: int = 500) -> list[dict]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT run_id AS document_id, environment, scenario, COUNT(*) AS chunk_count, "
                "SUM(CASE WHEN enabled = 1 THEN 1 ELSE 0 END) AS enabled_chunks, "
                "MAX(indexed_at) AS indexed_at "
                "FROM finding_memories WHERE environment = ? "
                "GROUP BY run_id, environment, scenario ORDER BY indexed_at DESC LIMIT ?",
                (environment, limit),
            ).fetchall()
        return [{**dict(row), "name": row["scenario"] or f"Run {str(row['document_id'])[-8:]}", "parse_status": "succeeded"} for row in rows]

    def all_findings(self, environment: str, limit: int = 500) -> list[dict]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT id, run_id, environment, scenario, severity, cwe_id, owasp_id, owasp_name, owasp_rank, technique_id, title, body, memory_kind, category, rationale, enabled, indexed_at, agent_node, verification, source_json"
                " FROM finding_memories WHERE environment = ? ORDER BY indexed_at ASC LIMIT ?",
                (environment, limit),
            ).fetchall()
        return [self._with_source(dict(row)) for row in rows]

    @staticmethod
    def _with_source(item: dict) -> dict:
        raw = item.pop("source_json", None)
        try:
            item["source"] = json.loads(raw) if raw else None
        except ValueError:
            item["source"] = None
        return item

    def list_provenance(self, environment: str, limit: int = 200) -> list[dict]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT payload_json FROM run_provenance WHERE environment = ? ORDER BY indexed_at DESC LIMIT ?",
                (environment, limit),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def provenance_documents(self, environment: str, limit: int) -> list[dict]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT run_id AS document_id, environment, scenario, indexed_at "
                "FROM run_provenance WHERE environment = ? ORDER BY indexed_at DESC LIMIT ?",
                (environment, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def ontology_graph(self, environment: str, limit: int = 2000, include_disabled: bool = True, owasp_by_cwe: dict[str, dict] | None = None) -> dict:
        """Return a LightRAG-shaped entity/relation graph for Run memory.

        Approved Runs are entities even when they produced no confirmed
        findings. Findings remain separate, evidence-backed entities.
        """
        findings = self.all_findings(environment, limit)
        if not include_disabled:
            findings = [item for item in findings if bool(item.get("enabled", 1))]

        nodes: dict[str, dict] = {}
        edges: dict[tuple[str, str, str], dict] = {}
        agent_ids: dict[tuple, str] = {}  # (run, node of the agent's own graph) -> the entity that stands for it here

        def add_node(
            node_id: str,
            entity_type: str,
            entity_name: str,
            description: str = "",
            properties: dict | None = None,
            source_id: str | None = None,
            evidence_id: int | None = None,
            enabled: bool = True,
        ) -> None:
            node = nodes.setdefault(node_id, {
                "id": node_id,
                "entity_name": entity_name,
                "entity_type": entity_type,
                "description": description,
                "properties": properties or {},
                "source_id": source_id,
                "source_ids": [],
                "evidence_ids": [],
                "evidence_count": 0,
                "enabled": enabled,
            })
            if source_id and source_id not in node["source_ids"]:
                node["source_ids"].append(source_id)
            if evidence_id is not None and evidence_id not in node["evidence_ids"]:
                node["evidence_ids"].append(evidence_id)
            node["evidence_count"] = len(node["evidence_ids"])
            node["enabled"] = node["enabled"] or enabled  # off only when every chunk behind it is off
            if entity_type == "Finding":
                node["properties"]["runs"] = len(node["source_ids"])

        def add_edge(
            source: str,
            target: str,
            relation: str,
            description: str,
            source_id: str,
            evidence_id: int | None,
            enabled: bool,
        ) -> None:
            key = (source, target, relation)
            edge = edges.setdefault(key, {
                "id": f"{source}|{relation}|{target}",
                "source": source,
                "target": target,
                "relation": relation,
                "description": description,
                "keywords": [relation],
                "weight": 0.0,
                "source_id": source_id,
                "source_ids": [],
                "evidence_ids": [],
                "evidence_count": 0,
                "enabled": enabled,
            })
            if source_id not in edge["source_ids"]:
                edge["source_ids"].append(source_id)
            if evidence_id is not None and evidence_id not in edge["evidence_ids"]:
                edge["evidence_ids"].append(evidence_id)
            edge["evidence_count"] = len(edge["evidence_ids"])
            edge["weight"] = float(edge["evidence_count"] or 1)
            edge["enabled"] = edge["enabled"] or enabled

        provenance = self.list_provenance(environment, limit)
        provenance_by_run = {
            str(item.get("run", {}).get("run_id")): item
            for item in provenance if isinstance(item.get("run"), dict) and item["run"].get("run_id")
        }
        source_runs: set[str] = set()
        for document in self.provenance_documents(environment, limit):
            run_id = str(document["document_id"])
            payload = provenance_by_run.get(run_id, {})
            run = payload.get("run") or {}
            score = payload.get("score") or {}
            scenario = str(document.get("scenario") or run.get("scenario") or "").strip()
            properties = {
                "run_id": run_id, "scenario": scenario or None,
                "status": run.get("status"), "source": payload.get("source"),
                "outcome": score.get("outcome") or score.get("status") or run.get("conclusion"),
                "indexed_at": document.get("indexed_at"),
            }
            source_runs.add(run_id)
            add_node(f"run:{run_id}", "Run", f"Run {run_id[-8:]}",
                     "Approved Run result", properties, run_id)
            if scenario:
                scenario_id = f"scenario:{scenario}"
                add_node(scenario_id, "Scenario", scenario,
                         "Scenario of an approved Run", {}, run_id)
                add_edge(f"run:{run_id}", scenario_id, "in_scenario",
                         "Run executed this scenario", run_id, None, True)

        for finding in findings:
            run_id = str(finding.get("run_id") or "unknown")
            source_id = run_id
            evidence_id = finding.get("id")
            enabled = bool(finding.get("enabled", 1))
            scenario = str(finding.get("scenario") or "").strip()
            title = str(finding.get("title") or "Unknown finding")
            body = str(finding.get("body") or title)

            if finding.get("memory_kind") == "run_memory":
                memory_node_id = f"run-memory:{evidence_id}"
                add_node(
                    memory_node_id,
                    "Run memory",
                    title,
                    body,
                    {"category": finding.get("category"), "rationale": finding.get("rationale"), "run_id": run_id, "enabled": enabled},
                    source_id,
                    evidence_id,
                    enabled,
                )
                source_runs.add(run_id)
                add_node(f"run:{run_id}", "Run", f"Run {run_id[-8:]}", "Run with curated memory", {"run_id": run_id}, source_id, evidence_id, enabled)
                add_edge(f"run:{run_id}", memory_node_id, "curated_for_agent", "LLM-curated memory from this Run", source_id, evidence_id, enabled)
                continue

            if finding.get("memory_kind") == "fact":
                fact_id = f"fact:{evidence_id}"
                agent_ids[(run_id, finding.get("agent_node"))] = fact_id
                add_node(fact_id, "Fact", title, body, {"run_id": run_id, "enabled": enabled, "verification": finding.get("verification")}, source_id, evidence_id, enabled)
                source_runs.add(run_id)
                add_node(f"run:{run_id}", "Run", f"Run {run_id[-8:]}", "Run that established facts", {"run_id": run_id}, source_id, evidence_id, enabled)
                add_edge(f"run:{run_id}", fact_id, "established_fact", "Run established this fact", source_id, evidence_id, enabled)
                continue

            # One entity per weakness: the same CWE under the same name found by many Runs is one node that says how many Runs found it.
            cwe_key, title_key = duplicate_key(finding)
            finding_key = hashlib.sha256(f"{cwe_key}|{title_key}".encode()).hexdigest()[:16]
            finding_node_id = f"finding:{finding_key}"
            add_node(
                finding_node_id,
                "Finding",
                title,
                body,
                {
                    "severity": finding.get("severity"),
                    "cwe_id": finding.get("cwe_id"),
                    "owasp_id": finding.get("owasp_id"),
                    "technique_id": finding.get("technique_id"),
                    "run_id": run_id,
                    "enabled": enabled,
                    "verification": finding.get("verification"),
                },
                source_id,
                evidence_id,
                enabled,
            )
            source_runs.add(run_id)
            if finding.get("agent_node") is not None:
                agent_ids[(run_id, finding["agent_node"])] = finding_node_id
            add_node(f"run:{run_id}", "Run", f"Run {run_id[-8:]}",
                     "Run with indexed findings", {"run_id": run_id},
                     run_id, evidence_id, enabled)
            add_edge(f"run:{run_id}", finding_node_id, "produced_finding",
                     "Run produced this finding", run_id, evidence_id, enabled)
            if scenario:
                scenario_id = f"scenario:{scenario}"
                add_node(scenario_id, "Scenario", scenario, "ARTEX scenario associated with the finding", {}, source_id, evidence_id, enabled)
                add_edge(finding_node_id, scenario_id, "in_scenario", "Finding belongs to this scenario", source_id, evidence_id, enabled)

            cwe_id = str(finding.get("cwe_id") or "").strip()
            if cwe_id:
                cwe_node_id = f"cwe:{cwe_id}"
                add_node(cwe_node_id, "CWE", cwe_id, "Common Weakness Enumeration", {}, source_id, evidence_id, enabled)
                add_edge(finding_node_id, cwe_node_id, "classified_as", "Finding is classified by CWE", source_id, evidence_id, enabled)

                owasp_id = str(finding.get("owasp_id") or "").strip()
                owasp = owasp_by_cwe.get(cwe_id) if not owasp_id and owasp_by_cwe else None
                owasp_id = owasp_id or str((owasp or {}).get("id") or "").strip()
                if owasp_id:
                    owasp_name = str(finding.get("owasp_name") or (owasp or {}).get("name") or owasp_id)
                    owasp_rank = finding.get("owasp_rank") if finding.get("owasp_rank") is not None else (owasp or {}).get("rank")
                    owasp_node_id = f"owasp:{owasp_id}"
                    add_node(
                        owasp_node_id,
                        "OWASP Top 10",
                        f"{owasp_id} · {owasp_name}",
                        "OWASP Top 10 category",
                        {"id": owasp_id, "name": owasp_name, "rank": owasp_rank},
                        source_id,
                        evidence_id,
                        enabled,
                    )
                    add_edge(cwe_node_id, owasp_node_id, "mapped_to_owasp", "CWE is mapped to an OWASP Top 10 category", source_id, evidence_id, enabled)

            technique_id = str(finding.get("technique_id") or "").strip()
            if technique_id:
                technique_node_id = f"technique:{technique_id}"
                add_node(technique_node_id, "ATT&CK Technique", technique_id, "MITRE ATT&CK technique", {}, source_id, evidence_id, enabled)
                add_edge(finding_node_id, technique_node_id, "uses_technique", "Finding is associated with ATT&CK technique", source_id, evidence_id, enabled)

        # How what the agent learned led from one thing to the next, as the agent itself recorded it.
        for link in self.agent_links(environment):
            source = agent_ids.get((link["run_id"], link["src"]))
            target = agent_ids.get((link["run_id"], link["dst"]))
            if source and target and source != target:
                add_edge(source, target, link["relation"], "Recorded by the agent while it explored", link["run_id"], None, True)

        degree: dict[str, int] = {node_id: 0 for node_id in nodes}
        for edge in edges.values():
            degree[edge["source"]] = degree.get(edge["source"], 0) + 1
            degree[edge["target"]] = degree.get(edge["target"], 0) + 1
        for node_id, node in nodes.items():
            node["degree"] = degree.get(node_id, 0)

        return {
            "environment": environment,
            "schema": {
                "name": "artex-run-memory-ontology",
                "version": 4,
                "entity_types": ["Run", "Fact", "Finding", "Run memory", "Scenario", "CWE", "OWASP Top 10", "ATT&CK Technique"],
                "relation_types": ["in_scenario", "established_fact", "produced_finding", "led_to", "supports", "curated_for_agent", "classified_as", "mapped_to_owasp", "uses_technique"],
                "provenance": "source_ids identify source Run IDs; evidence_ids point to indexed chunks; action lineage is exposed separately",
            },
            "nodes": list(nodes.values()),
            "edges": list(edges.values()),
            "stats": {
                "node_count": len(nodes), "edge_count": len(edges),
                "finding_count": sum(item.get("memory_kind") not in ("run_memory", "fact") for item in findings),
                "memory_count": sum(item.get("memory_kind") == "run_memory" for item in findings),
                "source_run_count": len(source_runs),
            },
        }
