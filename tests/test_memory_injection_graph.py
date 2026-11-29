from console.backend.archive_memory import ArchiveMemory


def test_external_reference_actually_given_to_agent_is_visible_in_graph(tmp_path):
    memory = ArchiveMemory(tmp_path / "memory.db")
    graph = memory.ontology_graph(
        "qa",
        injections=[{
            "job_id": "job-1",
            "query": "credential access",
            "run_ids": ["run-next"],
            "chunks": [{
                "id": "knowledge:attack:T1234",
                "memory_kind": "external_knowledge",
                "source": "attack",
                "external_id": "T1234",
                "title": "Example technique",
                "source_url": "https://attack.mitre.org/techniques/T1234/",
                "in_context": True,
            }],
        }],
    )

    reference = next(node for node in graph["nodes"] if node["entity_type"] == "Knowledge reference")
    assert reference["properties"]["external_id"] == "T1234"
    assert any(
        edge["source"] == reference["id"]
        and edge["target"] == "run:run-next"
        and edge["relation"] == "injected_into"
        for edge in graph["edges"]
    )
    assert graph["stats"]["injection_edge_count"] == 1


def test_reference_cut_by_context_budget_is_not_shown_as_given(tmp_path):
    memory = ArchiveMemory(tmp_path / "memory.db")
    graph = memory.ontology_graph(
        "qa",
        injections=[{
            "job_id": "job-1",
            "run_ids": ["run-next"],
            "chunks": [{
                "id": "knowledge:cve:CVE-2024-0001",
                "memory_kind": "external_knowledge",
                "external_id": "CVE-2024-0001",
                "in_context": False,
            }],
        }],
    )

    assert graph["stats"]["injection_edge_count"] == 0
    assert all(node["entity_type"] != "Knowledge reference" for node in graph["nodes"])
