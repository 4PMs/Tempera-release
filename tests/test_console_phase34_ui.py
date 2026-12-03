from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).parents[1]
FRONTEND = ROOT / "apps" / "console" / "frontend"
MANIFEST = ROOT / "apps" / "console" / "frontend.sha256"


def _manifest_hash(relative: str) -> str:
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        digest, path = line.split(maxsplit=1)
        if path == f"./{relative}":
            return digest
    raise AssertionError(f"missing frontend manifest entry: {relative}")


def test_phase34_extension_is_manifested_and_keeps_native_routes():
    extension = FRONTEND / "extensions" / "report-retest.js"
    source = extension.read_text(encoding="utf-8")
    assert "/api/runs/${encodeURIComponent(runId)}/report" in source
    assert "/api/runs/${encodeURIComponent(runId)}/report/export.docx" in source
    assert "/api/remediations" in source
    assert "/patches" in source
    assert "Not linked" in source
    assert sha256(extension.read_bytes()).hexdigest() == _manifest_hash("extensions/report-retest.js")


def test_report_retest_extension_is_loaded_once_by_the_shell():
    index = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert index.count("/extensions/report-retest.js") == 1
