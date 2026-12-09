"""Bring apps/console/frontend.sha256 in line with apps/console/frontend/ after an extension or the index page changed.

tests/console/test_product.py requires the list to name every file of the frontend, once, with its current SHA-256. This keeps the order of the
existing lines (so a change shows up as the lines that really changed), updates digests, drops files that are gone and appends new
files at the end in path order.

    python scripts/update-frontend-sha256.py
"""
import hashlib
from pathlib import Path

CONSOLE = Path(__file__).resolve().parents[1] / "apps" / "console"
FRONTEND = CONSOLE / "frontend"
LIST = CONSOLE / "frontend.sha256"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    files = {path.relative_to(FRONTEND).as_posix() for path in FRONTEND.rglob("*") if path.is_file()}
    newline = "\r\n" if b"\r\n" in LIST.read_bytes() else "\n"
    lines = LIST.read_text(encoding="utf-8").splitlines()
    kept = [row.split("  ./", 1)[1] for row in lines if row.split("  ./", 1)[1] in files]
    ordered = kept + sorted(files - set(kept))
    LIST.write_text(newline.join(f"{digest(FRONTEND / name)}  ./{name}" for name in ordered) + newline, encoding="utf-8", newline="")
    print(f"{len(ordered)} files listed, {len(files - set(kept))} added, {len(lines) - len(kept)} removed")


if __name__ == "__main__":
    main()
