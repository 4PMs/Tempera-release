"""Bounded, read-only semantic projection for ordinary HTML documents."""
from __future__ import annotations

from typing import Any

from lxml import etree, html

MAX_BLOCKS = 80
MAX_ITEMS = 40
MAX_TABLE_ROWS = 30
MAX_TABLE_CELLS = 20
MAX_TEXT_CHARS = 320
_BLOCK_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "table"})


def _text(node: Any) -> str:
    return " ".join("".join(node.itertext()).split())[:MAX_TEXT_CHARS]


def _has_document_content(root: Any) -> bool:
    return bool(root.xpath("//*[self::h1 or self::h2 or self::h3 or self::h4 or self::h5 or self::h6 or self::p or self::ul or self::ol or self::table]"))


def _list_items(node: Any) -> list[str]:
    items: list[str] = []
    for item in node.xpath("./li")[:MAX_ITEMS]:
        text = _text(item)
        if text:
            items.append(text)
    return items


def _table(node: Any) -> dict[str, Any]:
    rows: list[list[str]] = []
    headers: list[str] = []
    for row in node.xpath(".//tr")[:MAX_TABLE_ROWS]:
        cells = [" ".join("".join(cell.itertext()).split())[:MAX_TEXT_CHARS]
                 for cell in row.xpath("./th | ./td")[:MAX_TABLE_CELLS]]
        if cells:
            if not headers and row.xpath("./th"):
                headers = cells
            rows.append(cells)
    result: dict[str, Any] = {"rows": rows}
    if headers:
        result["headers"] = headers
    return result


def extract_html_document(body: bytes | str) -> dict[str, Any] | None:
    """Return a bounded semantic document view, or ``None`` for non-documents.

    External resources are never resolved and scripts are never executed. Raw
    response bytes and existing HTMLParser observations remain unchanged.
    """
    text = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else str(body)
    if "<" not in text or not text.strip():
        return None
    parser = etree.HTMLParser(recover=True, no_network=True)
    try:
        root = html.fromstring(text, parser=parser)
    except (etree.LxmlError, ValueError, TypeError):
        return None
    if not _has_document_content(root):
        return None

    blocks: list[dict[str, Any]] = []
    for node in root.iter():
        tag = str(getattr(node, "tag", "")).lower()
        if tag not in _BLOCK_TAGS or len(blocks) >= MAX_BLOCKS:
            continue
        if tag.startswith("h"):
            value = _text(node)
            if value:
                blocks.append({"type": "heading", "level": int(tag[1]), "text": value})
        elif tag == "p":
            value = _text(node)
            if value:
                blocks.append({"type": "paragraph", "text": value})
        elif tag in {"ul", "ol"}:
            items = _list_items(node)
            if items:
                blocks.append({"type": "list", "ordered": tag == "ol", "items": items})
        elif tag == "table":
            table = _table(node)
            if table["rows"]:
                blocks.append({"type": "table", **table})

    if not blocks:
        return None
    title = root.xpath("string(//title[1])").strip()
    result: dict[str, Any] = {"version": 1, "blocks": blocks}
    if title:
        result["title"] = " ".join(title.split())[:MAX_TEXT_CHARS]
    total_blocks = len(root.xpath("//*[self::h1 or self::h2 or self::h3 or self::h4 or self::h5 or self::h6 or self::p or self::ul or self::ol or self::table]"))
    if total_blocks > len(blocks):
        result["truncated"] = True
    return result
