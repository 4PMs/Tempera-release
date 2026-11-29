from __future__ import annotations
import hashlib
import json
import math
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from .persistence import db as sqlite_db

def duplicate_key(item: dict) -> tuple[str, str]:
    """Two chunks are the same finding when they are the same weakness under the same name: Runs of one scenario each produce one."""
    return ((item.get("cwe_id") or "").strip().upper(), (item.get("title") or "").strip().lower())

def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))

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
                    embedding  TEXT NOT NULL,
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
                (run_id,environment,scenario,title,body,memory_kind,category,rationale,embedding,enabled,indexed_at)
                VALUES(?,?,?,?,?,'run_memory','observation',?,'[]',0,?)""",
                (run["run_id"], environment, run.get("scenario"), f"보관 결과 · {run.get('scenario') or run['run_id']}",
                 f"Run {run['run_id']} · 기록 상태 {run['status']} · 기록된 결과 {result}",
                 "완료된 보관 Run의 결과를 참조하는 로컬 색인입니다.", reviewed_at))
            return True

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
        return [dict(row) for row in rows]

    def all_findings(self, environment: str, limit: int = 500) -> list[dict]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT id, run_id, environment, scenario, severity, cwe_id, owasp_id, owasp_name, owasp_rank, technique_id, title, body, memory_kind, category, rationale, enabled, indexed_at"
                " FROM finding_memories WHERE environment = ? ORDER BY indexed_at ASC LIMIT ?",
                (environment, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def similarity_graph(self, environment: str, threshold: float = 0.35) -> dict:
        with self._connection() as db:
            rows = db.execute(
                "SELECT run_id, scenario, severity, cwe_id, title, embedding, indexed_at"
                " FROM finding_memories WHERE environment = ? ORDER BY indexed_at DESC",
                (environment,),
            ).fetchall()

        # group by run_id
        runs: dict[str, dict] = {}
        for row in rows:
            rid = row["run_id"]
            if rid not in runs:
                runs[rid] = {
                    "run_id": rid,
                    "scenario": row["scenario"],
                    "indexed_at": row["indexed_at"],
                    "findings": [],
                    "cwe_ids": set(),
                    "vecs": [],
                }
            runs[rid]["findings"].append(row["title"])
            if row["cwe_id"]:
                runs[rid]["cwe_ids"].add(row["cwe_id"])
            runs[rid]["vecs"].append(json.loads(row["embedding"]))

        # mean embedding per run
        run_list = list(runs.values())
        for r in run_list:
            vecs = r["vecs"]
            dim = len(vecs[0]) if vecs else 0
            mean = [sum(v[i] for v in vecs) / len(vecs) for i in range(dim)]
            norm = math.sqrt(sum(x * x for x in mean)) or 1.0
            r["mean_vec"] = [x / norm for x in mean]
            r.pop("vecs")
            r["cwe_ids"] = sorted(r["cwe_ids"])

        # pairwise edges above threshold
        nodes = [
            {
                "run_id": r["run_id"],
                "scenario": r["scenario"],
                "finding_count": len(r["findings"]),
                "cwe_ids": r["cwe_ids"],
                "indexed_at": r["indexed_at"],
            }
            for r in run_list
        ]
        edges = []
        for i in range(len(run_list)):
            for j in range(i + 1, len(run_list)):
                a, b = run_list[i], run_list[j]
                sim = cosine(a["mean_vec"], b["mean_vec"])
                if sim >= threshold:
                    shared = sorted(set(a["cwe_ids"]) & set(b["cwe_ids"]))
                    edges.append({
                        "source": a["run_id"],
                        "target": b["run_id"],
                        "similarity": round(sim, 3),
                        "shared_cwes": shared,
                    })

        return {"nodes": nodes, "edges": edges}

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

    def ontology_graph(
        self,
        environment: str,
        limit: int = 2000,
        include_disabled: bool = True,
        owasp_by_cwe: dict[str, dict] | None = None,
        injections: list[dict] | None = None,
    ) -> dict:
        """Return a LightRAG-shaped entity/relation graph for Run memory.

        Approved Runs are entities even when they produced no confirmed
        findings. Findings remain separate, evidence-backed entities.
        """
        findings = self.all_findings(environment, limit)
        if not include_disabled:
            findings = [item for item in findings if bool(item.get("enabled", 1))]

        nodes: dict[str, dict] = {}
        edges: dict[tuple[str, str, str], dict] = {}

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
                },
                source_id,
                evidence_id,
                enabled,
            )
            source_runs.add(run_id)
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

        entity_by_evidence: dict[int, str] = {}
        for node_id, node in nodes.items():
            for evidence_id in node.get("evidence_ids") or []:
                entity_by_evidence[int(evidence_id)] = node_id
        injection_edge_keys: set[tuple[str, str]] = set()
        for injection in injections or []:
            job_id = str(injection.get("job_id") or "")
            query = str(injection.get("query") or "").strip()
            for chunk in injection.get("chunks") or []:
                if not chunk.get("in_context"):
                    continue
                if chunk.get("memory_kind") == "external_knowledge":
                    external_id = str(chunk.get("external_id") or chunk.get("id") or "").strip()
                    source = str(chunk.get("source") or "external").strip()
                    if not external_id:
                        continue
                    memory_node_id = f"knowledge:{source}:{external_id}"
                    add_node(
                        memory_node_id,
                        "Knowledge reference",
                        str(chunk.get("title") or external_id),
                        "External reference selected for an Agent Run",
                        {
                            "source": source,
                            "external_id": external_id,
                            "source_url": chunk.get("source_url"),
                            "applicability": "unverified",
                        },
                        None,
                        None,
                        True,
                    )
                    evidence_id = None
                else:
                    try:
                        evidence_id = int(chunk.get("id"))
                    except (TypeError, ValueError):
                        continue
                    memory_node_id = entity_by_evidence.get(evidence_id)
                    if memory_node_id is None:
                        continue
                reason = str(chunk.get("rationale") or "").strip()
                description = reason or (f"Selected for query: {query[:240]}" if query else "Selected for agent context")
                for run_id_value in injection.get("run_ids") or []:
                    run_id = str(run_id_value or "").strip()
                    if not run_id:
                        continue
                    target_id = f"run:{run_id}"
                    add_node(
                        target_id,
                        "Run",
                        f"Run {run_id[-8:]}",
                        "Run that received indexed memory",
                        {"run_id": run_id, "memory_job_id": job_id},
                        run_id,
                        evidence_id,
                        True,
                    )
                    add_edge(
                        memory_node_id,
                        target_id,
                        "injected_into",
                        description,
                        run_id,
                        evidence_id,
                        True,
                    )
                    injection_edge_keys.add((memory_node_id, target_id))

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
                "version": 5,
                "entity_types": ["Run", "Finding", "Run memory", "Knowledge reference", "Scenario", "CWE", "OWASP Top 10", "ATT&CK Technique"],
                "relation_types": ["in_scenario", "produced_finding", "curated_for_agent", "injected_into", "classified_as", "mapped_to_owasp", "uses_technique"],
                "provenance": "source_ids identify source Run IDs; evidence_ids point to indexed chunks; action lineage is exposed separately",
            },
            "nodes": list(nodes.values()),
            "edges": list(edges.values()),
            "stats": {
                "node_count": len(nodes), "edge_count": len(edges),
                "finding_count": sum(item.get("memory_kind") != "run_memory" for item in findings),
                "memory_count": sum(item.get("memory_kind") == "run_memory" for item in findings),
                "source_run_count": len(source_runs),
                "injection_edge_count": len(injection_edge_keys),
            },
        }
