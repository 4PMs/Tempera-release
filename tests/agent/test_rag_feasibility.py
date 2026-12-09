"""Guards for the offline RAG feasibility tooling (scripts/rag_feasibility). The tooling is not part of the product."""
import ast, sqlite3, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "rag_feasibility"))
import offline_eval as ev  # noqa: E402

KB = ev.KB


def _funcs_referencing(path: Path, needle: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        if any(isinstance(n, ast.Constant) and isinstance(n.value, str) and needle in n.value for n in ast.walk(fn)):
            out.add(fn.name)
    return out


def test_ground_truth_is_read_only_by_scoring():
    src = ROOT / "scripts" / "rag_feasibility" / "offline_eval.py"
    # sample.json carries real/category/CWE truth; load_cases reads only the case names
    assert _funcs_referencing(src, "sample.json") == {"load_cases", "cmd_score"}
    assert "expectedresults" not in (ROOT / "scripts/rag_feasibility/kb_build.py").read_text(encoding="utf-8").split("LEAK_MARKERS")[2]


def test_load_cases_returns_names_only():
    cases = ev.load_cases()
    assert len(cases) == 44 and all(isinstance(c, str) and c.startswith("BenchmarkTest") for c in cases)


def test_on_prompt_marks_knowledge_as_non_evidence_and_off_has_none():
    obs = [{"method": "GET", "url": "/benchmark/x-00/BenchmarkTest00001.html", "status": 200, "body": "<form>", "body_bytes": 6}]
    hits = [{"source": "MITRE CWE", "version": "v5.0", "doc_id": "CWE-89", "text": "SQL injection"}]
    _, off = ev.build_prompt(obs, "off", False)
    _, on = ev.build_prompt(obs, "on", False, hits)
    assert "REFERENCE KNOWLEDGE" not in off and "CWE-89" not in off
    assert "NOT evidence" in on and "[MITRE CWE CWE-89 · v5.0]" in on
    assert on.startswith(off)  # identical observations, knowledge appended only


def test_masking_removes_category_and_case_id():
    assert ev.mask("/benchmark/sqli-00/BenchmarkTest00123.html") == "/app/page.html"


@pytest.mark.skipif(not KB.exists(), reason="kb not built")
def test_kb_has_no_benchmark_material_and_keeps_provenance():
    db = sqlite3.connect(f"file:{KB}?mode=ro", uri=True)
    for marker in ("BenchmarkTest", "expectedresults", "BenchmarkJava"):
        assert db.execute("SELECT COUNT(*) FROM chunks WHERE text LIKE ? OR title LIKE ?", (f"%{marker}%",) * 2).fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM chunks WHERE version='' OR doc_id='' OR url=''").fetchone()[0] == 0
    assert {r[0] for r in db.execute("SELECT DISTINCT source FROM chunks")} == {"MITRE CWE", "OWASP ASVS", "OWASP WSTG", "OWASP Cheat Sheet"}


@pytest.mark.skipif(not KB.exists(), reason="kb not built")
def test_hypothesis_lookup_returns_exact_cwe_definition():
    assert ev.retrieve([], ["SQL Injection CWE-89"])[0]["doc_id"] == "CWE-89"
