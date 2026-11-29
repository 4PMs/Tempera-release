from __future__ import annotations
from contextlib import contextmanager, closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import sqlite3
import httpx
import os
import tempfile
import threading
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from collections import Counter

CISA_KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
NVD_CVE_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
KISA_VULNERABILITY_RSS_URL = "https://www.boho.or.kr/kr/rss.do?bbsId=B0000302"
POLL_INTERVAL_SECONDS = 900  # 15 minutes
# shortcut: only recent NVD publications, widen/backfill when historical NVD import is needed
NVD_LOOKBACK_DAYS = 2


class ArchivedKev:
    def __init__(self, path):
        self.path = path
        self._lock = threading.RLock()
        if not path.exists():
            seed = Path(__file__).parent / "data" / "kev.sqlite"
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                temp_path = Path(tmp.name)
            try:
                with closing(sqlite3.connect(seed.as_uri() + "?mode=ro", uri=True)) as source:
                    with closing(sqlite3.connect(temp_path)) as target:
                        source.backup(target)
                try:
                    os.link(temp_path, path)
                except FileExistsError:
                    pass
            finally:
                temp_path.unlink(missing_ok=True)

    def refresh(self):
        with self._lock:
            return _fetch_and_store(self)

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def query(
        self,
        search: str = "",
        vendor: str = "",
        ransomware_only: bool = False,
        offset: int = 0,
        limit: int = 50,
    ) -> dict[str, Any]:
        import json
        conditions: list[str] = []
        params: list[Any] = []
        if search:
            conditions.append(
                "(cve_id LIKE ? OR vendor LIKE ? OR product LIKE ? OR vuln_name LIKE ?)"
            )
            pattern = f"%{search}%"
            params.extend([pattern, pattern, pattern, pattern])
        if vendor:
            conditions.append("vendor = ?")
            params.append(vendor)
        if ransomware_only:
            conditions.append("ransomware_use = 'Known'")
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        with self._connect() as db:
            total_row = db.execute(f"SELECT COUNT(*) FROM kev_entries {where}", params).fetchone()
            total = total_row[0] if total_row else 0
            rows = db.execute(
                f"""
                SELECT cve_id, vendor, product, vuln_name, date_added,
                       short_description, required_action, due_date,
                       ransomware_use, cwes_json, notes, source, source_url
                FROM kev_entries {where}
                ORDER BY CASE
                           WHEN instr(source, 'CISA KEV') > 0 THEN 0
                           WHEN instr(source, 'KISA') > 0 THEN 1
                           ELSE 2
                         END,
                         date_added DESC, cve_id
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        items = [
            {
                "cve_id": row["cve_id"],
                "vendor": row["vendor"],
                "product": row["product"],
                "vuln_name": row["vuln_name"],
                "date_added": row["date_added"],
                "short_description": row["short_description"],
                "required_action": row["required_action"],
                "due_date": row["due_date"],
                "ransomware_use": row["ransomware_use"],
                "cwes": json.loads(row["cwes_json"] or "[]"),
                "notes": row["notes"],
                "source": row["source"],
                "source_url": row["source_url"],
            }
            for row in rows
        ]
        return {"items": items, "total": total, "offset": offset, "limit": limit}

    def stats(self) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        today = now.strftime("%Y-%m-%d")
        cutoff_7d  = (now - timedelta(days=7)).strftime("%Y-%m-%d")
        cutoff_30d = (now - timedelta(days=30)).strftime("%Y-%m-%d")
        month_index = now.year * 12 + now.month - 1
        first_month_index = month_index - 11
        first_month_year, first_month = divmod(first_month_index, 12)
        cutoff_12m = f"{first_month_year:04d}-{first_month + 1:02d}-01"
        with self._connect() as db:
            total = (db.execute("SELECT COUNT(*) FROM kev_entries").fetchone() or [0])[0]
            new_7d  = (db.execute("SELECT COUNT(*) FROM kev_entries WHERE date_added >= ?", (cutoff_7d,)).fetchone() or [0])[0]
            new_30d = (db.execute("SELECT COUNT(*) FROM kev_entries WHERE date_added >= ?", (cutoff_30d,)).fetchone() or [0])[0]
            ransomware = (db.execute("SELECT COUNT(*) FROM kev_entries WHERE ransomware_use = 'Known'").fetchone() or [0])[0]
            overdue    = (db.execute("SELECT COUNT(*) FROM kev_entries WHERE due_date IS NOT NULL AND due_date < ?", (today,)).fetchone() or [0])[0]
            monthly_rows = db.execute(
                "SELECT strftime('%Y-%m', date_added) AS month, COUNT(*) AS cnt"
                " FROM kev_entries WHERE date_added >= ?"
                " GROUP BY month ORDER BY month",
                (cutoff_12m,),
            ).fetchall()
            meta = {row["key"]: row["value"] for row in db.execute("SELECT key, value FROM kev_meta").fetchall()}
        monthly_by_month = {row["month"]: row["cnt"] for row in monthly_rows}
        monthly_counts = []
        overdue_monthly = []
        with self._connect() as db:
            for index in range(first_month_index, month_index + 1):
                year, month = divmod(index, 12)
                key = f"{year:04d}-{month + 1:02d}"
                monthly_counts.append({"month": key, "count": monthly_by_month.get(key, 0)})
                # How many entries were past their due date at the end of that month (today, for the current one).
                next_year, next_month = divmod(index + 1, 12)
                month_end = min((datetime(next_year, next_month + 1, 1, tzinfo=timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d"), today)
                count = (db.execute(
                    "SELECT COUNT(*) FROM kev_entries WHERE date_added <= ? AND due_date IS NOT NULL AND due_date < ?",
                    (month_end, month_end),
                ).fetchone() or [0])[0]
                overdue_monthly.append({"month": key, "count": count})
        return {
            "total": total,
            "new_7d": new_7d,
            "new_30d": new_30d,
            "ransomware_count": ransomware,
            "overdue_count": overdue,
            "monthly_counts": monthly_counts,
            "overdue_monthly": overdue_monthly,
            "last_updated": meta.get("last_updated"),
            "catalog_version": meta.get("catalog_version"),
        }

    def vendors(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT vendor, COUNT(*) as cnt FROM kev_entries GROUP BY vendor ORDER BY cnt DESC LIMIT 100"
            ).fetchall()
        return [{"value": row["vendor"], "count": row["cnt"]} for row in rows]

    def upsert_entries(self, entries: list[dict[str, Any]], catalog_version: str) -> int:
        import json
        with self._lock, self._connect() as db:
            db.executemany(
                """
                INSERT INTO kev_entries
                    (cve_id, vendor, product, vuln_name, date_added,
                     short_description, required_action, due_date,
                     ransomware_use, cwes_json, notes, source, source_url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cve_id) DO UPDATE SET
                    vendor=CASE WHEN instr(kev_entries.source, 'CISA KEV') > 0 AND excluded.source <> 'CISA KEV' THEN kev_entries.vendor ELSE excluded.vendor END,
                    product=CASE WHEN instr(kev_entries.source, 'CISA KEV') > 0 AND excluded.source <> 'CISA KEV' THEN kev_entries.product ELSE excluded.product END,
                    vuln_name=CASE WHEN instr(kev_entries.source, 'CISA KEV') > 0 AND excluded.source <> 'CISA KEV' THEN kev_entries.vuln_name ELSE excluded.vuln_name END,
                    date_added=CASE WHEN instr(kev_entries.source, 'CISA KEV') > 0 AND excluded.source <> 'CISA KEV' THEN kev_entries.date_added ELSE excluded.date_added END,
                    short_description=COALESCE(excluded.short_description, kev_entries.short_description),
                    required_action=COALESCE(excluded.required_action, kev_entries.required_action),
                    due_date=COALESCE(excluded.due_date, kev_entries.due_date),
                    ransomware_use=COALESCE(excluded.ransomware_use, kev_entries.ransomware_use),
                    cwes_json=CASE WHEN excluded.cwes_json = '[]' THEN kev_entries.cwes_json ELSE excluded.cwes_json END,
                    notes=COALESCE(excluded.notes, kev_entries.notes),
                    source=CASE WHEN instr(kev_entries.source, excluded.source) > 0
                                THEN kev_entries.source
                                ELSE kev_entries.source || ', ' || excluded.source END,
                    source_url=COALESCE(excluded.source_url, kev_entries.source_url)
                """,
                [
                    (
                        e.get("cveID", ""),
                        e.get("vendorProject", ""),
                        e.get("product", ""),
                        e.get("vulnerabilityName", ""),
                        e.get("dateAdded", ""),
                        e.get("shortDescription"),
                        e.get("requiredAction"),
                        e.get("dueDate"),
                        e.get("knownRansomwareCampaignUse"),
                        json.dumps(e.get("cwes") or []),
                        e.get("notes"),
                        e.get("_source", "CISA KEV"),
                        e.get("_source_url"),
                    )
                    for e in entries if e.get("cveID")
                ],
            )
            now = datetime.now(timezone.utc).isoformat()
            db.execute(
                "INSERT INTO kev_meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                ("last_updated", now),
            )
            db.execute(
                "INSERT INTO kev_meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value WHERE excluded.value <> ''",
                ("catalog_version", catalog_version),
            )
            return len(entries)


def _cpe_display(value: str) -> str:
    return value.replace("\\:", "/").replace("\\_", "_").replace("\\-", "-").replace("_", " ").strip()


def _nvd_cpe_products(cve: dict[str, Any]) -> tuple[str, str]:
    products: list[tuple[str, str]] = []

    def visit(nodes: list[dict[str, Any]]) -> None:
        for node in nodes:
            visit(node.get("nodes") or [])
            for match in node.get("cpeMatch") or []:
                criteria = str(match.get("criteria") or "")
                parts = criteria.split(":")
                if len(parts) >= 5 and parts[0] == "cpe" and parts[1] == "2.3":
                    products.append((_cpe_display(parts[3]), _cpe_display(parts[4])))
                elif criteria.startswith("cpe:/"):
                    legacy = criteria[5:].split(":")
                    if len(legacy) >= 3:
                        products.append((_cpe_display(legacy[1]), _cpe_display(legacy[2])))
            visit(node.get("children") or [])

    visit(cve.get("configurations") or [])
    unique = list(dict.fromkeys((vendor, product) for vendor, product in products if vendor and product))
    if not unique:
        return "NVD", "CVE"
    vendors = list(dict.fromkeys(vendor for vendor, _product in unique))
    product_names = list(dict.fromkeys(product for _vendor, product in unique))
    return ", ".join(vendors[:3]), ", ".join(product_names[:3])


def _nvd_entries(data: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for item in data.get("vulnerabilities") or []:
        cve = item.get("cve") or {}
        cve_id = cve.get("id")
        if not cve_id:
            continue
        descriptions = cve.get("descriptions") or []
        description = next((d.get("value") for d in descriptions if d.get("lang") == "en"), None)
        weaknesses = []
        for weakness in cve.get("weaknesses") or []:
            weaknesses.extend(
                value.get("value")
                for description_item in weakness.get("description") or []
                for value in [description_item]
                if value.get("value")
            )
        references = cve.get("references") or []
        vendor, product = _nvd_cpe_products(cve)
        entries.append({
            "cveID": cve_id,
            "vendorProject": vendor,
            "product": product,
            "vulnerabilityName": (description or cve_id)[:300],
            "dateAdded": (cve.get("published") or "")[:10],
            "shortDescription": description,
            "cwes": weaknesses,
            "_source": "NVD",
            "_source_url": (references[0].get("url") if references else None),
        })
    return entries


def _kisa_entries(xml_text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    root = ET.fromstring(xml_text)
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        cve_match = re.search(r"CVE-\d{4}-\d+", title, re.IGNORECASE)
        if not cve_match:
            continue
        pub_date = (item.findtext("pubDate") or "").strip()
        try:
            date_added = parsedate_to_datetime(pub_date).date().isoformat()
        except (TypeError, ValueError, OverflowError):
            date_added = pub_date[:10]
        entries.append({
            "cveID": cve_match.group(0).upper(),
            "vendorProject": "KISA",
            "product": "KISA 취약점 정보",
            "vulnerabilityName": title,
            "dateAdded": date_added,
            "shortDescription": title,
            "_source": "KISA",
            "_source_url": (item.findtext("link") or "").strip() or None,
        })
    return entries


def _fetch_and_store(store: ThreatIntelStore) -> dict[str, Any]:
    results: dict[str, Any] = {}
    errors: list[str] = []
    total = 0

    try:
        response = httpx.get(CISA_KEV_URL, timeout=30, follow_redirects=True)
        response.raise_for_status()
        data = response.json()
        entries = data.get("vulnerabilities") or []
        version = data.get("catalogVersion", "")
        count = store.upsert_entries(entries, version)
        results["CISA KEV"] = count
        total += count
    except Exception as exc:
        errors.append(f"CISA KEV: {exc}")

    try:
        now = datetime.now(timezone.utc)
        params = {
            "pubStartDate": (now - timedelta(days=NVD_LOOKBACK_DAYS)).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "pubEndDate": (now + timedelta(days=1)).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "resultsPerPage": 2000,
        }
        response = httpx.get(NVD_CVE_URL, params=params, timeout=30, follow_redirects=True)
        response.raise_for_status()
        entries = _nvd_entries(response.json())
        count = store.upsert_entries(entries, "")
        results["NVD"] = count
        total += count
    except Exception as exc:
        errors.append(f"NVD: {exc}")

    try:
        response = httpx.get(KISA_VULNERABILITY_RSS_URL, timeout=30, follow_redirects=True)
        response.raise_for_status()
        entries = _kisa_entries(response.text)
        count = store.upsert_entries(entries, "")
        results["KISA"] = count
        total += count
    except Exception as exc:
        errors.append(f"KISA: {exc}")

    if not results:
        return {"ok": False, "error": "; ".join(errors) or "all sources failed"}
    return {
        "ok": True,
        "count": total,
        "sources": results,
        "errors": errors,
    }
