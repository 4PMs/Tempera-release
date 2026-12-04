"""Build the lightweight security-knowledge index (SQLite FTS5, stdlib only) from OFFICIAL sources.

Offline feasibility tool. NOT wired into the product. Reference knowledge only: a retrieved chunk is neither evidence
nor authority to act.

Sources (each chunk keeps source, version/commit, doc id, title, url):
  - MITRE CWE catalog XML (Weaknesses; Deprecated skipped; code examples / observed CVE examples NOT indexed)
  - OWASP ASVS (markdown requirements)
  - OWASP WSTG (markdown test guides)
  - OWASP Cheat Sheet Series (markdown, split by H2)

Excluded by construction: anything about OWASP BenchmarkJava (expected-results CSV, per-case truth, test source). A hard
guard aborts the build if any chunk mentions those markers.

usage: python -I kb_build.py --src <dir with cwe/ asvs/ wstg/ cheatsheets/> --out <kb.sqlite3> [--manifest <json>]
"""
from __future__ import annotations
import argparse, hashlib, json, re, sqlite3, subprocess, sys, xml.etree.ElementTree as ET
from pathlib import Path

LEAK_MARKERS = ("BenchmarkTest", "expectedresults", "OWASP Benchmark Project expected", "BenchmarkJava")
MAX_CHUNK = 1400  # chars kept per chunk; keeps retrieval cost bounded
NS = {"c": "http://cwe.mitre.org/cwe-8", "x": "http://www.w3.org/1999/xhtml"}


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _itertext(el) -> str:
    return _clean("".join(el.itertext())) if el is not None else ""


def _git_head(repo: Path) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def cwe_chunks(xml_path: Path):
    root = ET.parse(xml_path).getroot()
    version = root.get("Version", "?")
    for w in root.iterfind(".//c:Weaknesses/c:Weakness", NS):
        if w.get("Status") == "Deprecated":
            continue
        wid = f"CWE-{w.get('ID')}"
        desc = _itertext(w.find("c:Description", NS))
        ext = _itertext(w.find("c:Extended_Description", NS))
        parents = [f"CWE-{r.get('CWE_ID')}" for r in w.iterfind("c:Related_Weaknesses/c:Related_Weakness", NS)
                   if r.get("Nature") == "ChildOf"]
        usage = ""
        mn = w.find("c:Mapping_Notes/c:Usage", NS)
        if mn is not None and mn.text:
            usage = mn.text.strip()
        detect = _clean("; ".join(_itertext(d.find("c:Method", NS)) + ": " + _itertext(d.find("c:Description", NS))
                                  for d in w.iterfind("c:Detection_Methods/c:Detection_Method", NS)))
        head = f"{wid} {w.get('Name')} [{w.get('Abstraction')}; mapping usage: {usage or 'n/a'}]"
        if parents:
            head += f" ChildOf {', '.join(parents)}"
        body = _clean(f"{desc} {ext}")
        if detect:
            body += f" Detection: {detect}"
        yield dict(source="MITRE CWE", version=f"v{version}", doc_id=wid, title=w.get("Name"),
                   section="", url=f"https://cwe.mitre.org/data/definitions/{w.get('ID')}.html",
                   text=(head + ". " + body)[:MAX_CHUNK])


def _md_sections(path: Path, level: int):
    """Split markdown on headings of `level` (e.g. 2 -> '## '); yields (heading, text)."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"^---\n.*?\n---\n", "", raw, flags=re.S)  # front matter
    pat = re.compile(rf"^{'#' * level}\s+(.+)$", re.M)
    marks = list(pat.finditer(raw))
    if not marks:
        yield "", raw
        return
    if marks[0].start() > 0 and raw[: marks[0].start()].strip():
        yield "", raw[: marks[0].start()]
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(raw)
        yield m.group(1).strip(), raw[m.end():end]


def _split_long(text: str, limit: int = MAX_CHUNK):
    text = _clean(re.sub(r"```.*?```", " ", text, flags=re.S))  # drop code blocks
    text = re.sub(r"[#>*_`|]+", " ", text)
    text = _clean(text)
    for i in range(0, len(text), limit):
        piece = text[i:i + limit]
        if len(piece) > 80:
            yield piece


def asvs_chunks(repo: Path):
    commit = _git_head(repo)
    base = repo / "5.0" / "en"
    for f in sorted(base.glob("0x*-V*.md")):
        chapter = f.stem
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^\|\s*\*{0,2}(v?\d+\.\d+\.\d+)\*{0,2}\s*\|\s*(.+?)\s*\|", line)
            if not m:
                continue
            rid = m.group(1).lstrip("v")
            yield dict(source="OWASP ASVS", version=f"5.0 @{commit[:10]}", doc_id=f"ASVS-{rid}", title=_clean(m.group(2))[:120],
                       section=chapter, url="https://github.com/OWASP/ASVS/tree/master/5.0/en/" + f.name,
                       text=f"ASVS {rid}: " + _clean(re.sub(r"[*_`]", "", m.group(2)))[:MAX_CHUNK])


def wstg_chunks(repo: Path):
    commit = _git_head(repo)
    doc = repo / "document"
    for f in sorted(doc.rglob("*.md")):
        rel = f.relative_to(doc).as_posix()
        m = re.search(r"(\d+(?:\.\d+)+)", f.stem) or re.search(r"(\d{2}-[^/]+)/", rel)
        if not re.search(r"/\d\d-[^/]+/\d\d-", "/" + rel):
            continue  # only numbered test guides
        title = ""
        t = re.search(r"^#\s+(.+)$", f.read_text(encoding="utf-8", errors="replace"), re.M)
        if t:
            title = t.group(1).strip()
        tid = re.search(r"WSTG-[A-Z]+-\d+", f.read_text(encoding="utf-8", errors="replace"))
        doc_id = tid.group(0) if tid else "WSTG:" + rel
        for head, txt in _md_sections(f, 2):
            if re.match(r"(?i)(references|remediation|tools|related)", head):
                continue
            for n, piece in enumerate(_split_long(txt)):
                yield dict(source="OWASP WSTG", version=f"@{commit[:10]}", doc_id=doc_id, title=title, section=head,
                           url="https://github.com/OWASP/wstg/blob/master/document/" + rel,
                           text=(f"{doc_id} {title} / {head}: " + piece)[:MAX_CHUNK + 100])


def cheatsheet_chunks(repo: Path):
    commit = _git_head(repo)
    for f in sorted((repo / "cheatsheets").glob("*.md")):
        title = f.stem.replace("_", " ")
        for head, txt in _md_sections(f, 2):
            if re.match(r"(?i)(references|further reading|related|tools)", head):
                continue
            for piece in _split_long(txt):
                yield dict(source="OWASP Cheat Sheet", version=f"@{commit[:10]}", doc_id=f.stem, title=title, section=head,
                           url="https://cheatsheetseries.owasp.org/cheatsheets/" + f.stem + ".html",
                           text=(f"{title} / {head}: " + piece)[:MAX_CHUNK + 100])


def build(src: Path, out: Path, manifest: Path | None):
    import zipfile
    cwe_dir = src / "cwe"
    xmls = list(cwe_dir.rglob("cwec_v*.xml"))
    if not xmls:
        z = next(cwe_dir.glob("*.zip"))
        zipfile.ZipFile(z).extractall(cwe_dir / "x")
        xmls = list(cwe_dir.rglob("cwec_v*.xml"))
    chunks = []
    chunks += cwe_chunks(xmls[0])
    chunks += asvs_chunks(src / "asvs")
    chunks += wstg_chunks(src / "wstg")
    chunks += cheatsheet_chunks(src / "cheatsheets")
    for c in chunks:
        hay = " ".join(str(v) for v in c.values())
        for m in LEAK_MARKERS:
            if m.lower() in hay.lower():
                raise SystemExit(f"LEAK GUARD: chunk {c['doc_id']} mentions {m!r}; refusing to build")
    if out.exists():
        out.unlink()
    db = sqlite3.connect(out)
    db.execute("CREATE TABLE chunks(id INTEGER PRIMARY KEY, source TEXT, version TEXT, doc_id TEXT, title TEXT, section TEXT, url TEXT, text TEXT)")
    db.execute("CREATE VIRTUAL TABLE chunks_fts USING fts5(title, section, text, content='chunks', content_rowid='id', tokenize='porter unicode61')")
    for c in chunks:
        cur = db.execute("INSERT INTO chunks(source,version,doc_id,title,section,url,text) VALUES(?,?,?,?,?,?,?)",
                         (c["source"], c["version"], c["doc_id"], c["title"], c["section"], c["url"], c["text"]))
        db.execute("INSERT INTO chunks_fts(rowid,title,section,text) VALUES(?,?,?,?)", (cur.lastrowid, c["title"], c["section"], c["text"]))
    db.commit()
    counts = {s: n for s, n in db.execute("SELECT source, COUNT(*) FROM chunks GROUP BY source")}
    db.close()
    info = {"chunks": len(chunks), "by_source": counts,
            "versions": {"cwe": xmls[0].name, "asvs": _git_head(src / "asvs"), "wstg": _git_head(src / "wstg"),
                         "cheatsheets": _git_head(src / "cheatsheets")},
            "kb_sha256": hashlib.sha256(out.read_bytes()).hexdigest(), "leak_markers_checked": list(LEAK_MARKERS)}
    if manifest:
        manifest.write_text(json.dumps(info, indent=1), encoding="utf-8")
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--manifest", type=Path)
    a = ap.parse_args()
    build(a.src, a.out, a.manifest)
