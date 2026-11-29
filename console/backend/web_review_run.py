"""Render previously archived web reviews for the standard Run report."""
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from .archive import sha
from uuid import UUID, uuid5

from .reporting.report import Finding, MethodItem


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def publish(record, runs_dir):
    run_id = str(UUID(record["id"]))
    target = runs_dir / run_id
    if target.exists():
        if (target / "web-review.json").is_file() and json.loads((target / "web-review.json").read_bytes()) == record:
            return
        raise FileExistsError(f"Run ID already in use: {run_id}")

    attempts = [record]
    title = "웹 응답 확인"
    config = {"run_id": run_id, "scenario": title, "environment": record["environment"],
              "target_url": record["url"], "started_at": record["observed_at"],
              "run_profile": "assessment", "execution_mode": "web_review"}
    received = sum(page.get("http_status") is not None for page in attempts)
    if not received:
        status = "failed"
    elif received < len(attempts) or "한도 도달" in record["status"]:
        status = "partial"
    else:
        status = "completed"
    result = {"status": status, "metrics": {"steps": len(attempts)},
              "termination": {"reason": record["status"]}, "finished_at": record.get("finished_at")}
    with TemporaryDirectory(dir=runs_dir, prefix=".web-review-") as temp:
        stage = Path(temp) / "run"
        stage.mkdir()
        write_json(stage / "config.json", config)
        write_json(stage / "result.json", result)
        write_json(stage / "web-review.json", record)
        with (stage / "events.jsonl").open("w", encoding="utf-8") as stream:
            for seq, page in enumerate(attempts, 1):
                event = {"seq": seq, "action_id": f"http-{seq}", "method": page["method"], "path": page["url"],
                         "kind": "http_response", "status_code": page["http_status"],
                         "timestamp": page.get("observed_at"), "source": "web_review"}
                stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        inventory = {p.name: {"bytes": p.stat().st_size, "sha256": sha(p)} for p in stage.iterdir()}
        write_json(stage / ".inventory.json", {"agent": inventory, "gateway": {}})
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise
            publish(record, runs_dir)  # Another process may have published the identical record.


def fill_report(doc, record):
    attempts = record["pages"] if record.get("scope") == "site" else [record]
    statuses = Counter(page["http_status"] for page in attempts)
    failures = statuses.pop(None, 0)
    groups = defaultdict(list)
    for seq, page in enumerate(attempts, 1):
        for check in page["checks"]:
            groups[check["name"]].append((seq, page, check))

    summary = [record.get("coverage") or record["status"]]
    if statuses:
        summary.append(" · ".join(f"HTTP {code} {count}건" for code, count in sorted(statuses.items())))
    if failures:
        summary.append(f"응답 미수신 {failures}건")
    for name, rows in groups.items():
        states = Counter(check["state"] for _, _, check in rows)
        note = " · ".join(f"{state} {count}건" for state, count in states.items())
        key = str(uuid5(UUID(record["id"]), name))
        has_evidence = any(state not in {"미점검", "해당 없음"} for state in states)
        doc.methodology.append(MethodItem(id=key, group="웹 설정", name=name, note=note,
                                          checked=has_evidence, result="observed" if has_evidence else "unmeasured"))
        flagged = [(seq, page, check) for seq, page, check in rows if check["state"] == "검토"]
        if flagged:
            summary.append(f"{name} 검토 필요 · {len(flagged)}개 응답")
            evidence = [f"{page['url']} (HTTP {page['http_status']}) · {check['evidence']}" for _, page, check in flagged]
            recommendations = {
                "HSTS max-age": "HTTPS 응답에 적용한 Strict-Transport-Security 값과 max-age를 확인하세요.",
                "Content-Security-Policy 헤더": "해당 응답이 HTML 문서인지 확인하고, 문서에 적용할 콘텐츠 보안 정책을 검토하세요.",
                "X-Content-Type-Options": "해당 리소스의 Content-Type이 정확한지 확인하고 nosniff 설정을 검토하세요.",
                "쿠키 Secure": "HTTPS에서만 전송해야 하는 쿠키에 Secure 속성이 있는지 확인하세요.",
                "쿠키 HttpOnly": "스크립트에서 읽을 필요가 없는 세션 쿠키에 HttpOnly 속성이 있는지 확인하세요.",
                "쿠키 SameSite": "교차 사이트 요청이 필요한 쿠키를 구분하고 용도에 맞는 SameSite 값을 확인하세요.",
            }
            doc.findings.append(Finding(id=key, title=name, tags=["설정 검토"], recommendation=recommendations.get(name, ""),
                                        summary="\n".join(evidence), affected_components=[p["url"] for _, p, _ in flagged],
                                        evidence_refs=[f"http-{seq}" for seq, _, _ in flagged]))
    if not doc.findings and statuses:
        summary.append("수신한 응답의 점검 항목 중 설정 검토로 분류된 항목은 0건입니다.")
    if failures:
        summary.extend(f"{page['url']} · {page['status']}" for page in attempts if page["http_status"] is None)
    doc.executive_summary = "\n".join(summary)
    doc.scope.objective = "공개 HTTP 응답에서 전송 보안, 응답 헤더, 쿠키 속성의 설정을 확인합니다."
    if record.get("scope") == "registered_endpoint":
        doc.scope.objective = "등록한 주소의 HTTP 응답과 응답 헤더 유무를 확인합니다."
    doc.scope.text = record.get("coverage") or "지정한 주소의 첫 HTTPS 응답"
    if record.get("scope") == "registered_endpoint":
        doc.scope.text += f"\nRun ID · {record['id']}\n{record['method']} · HTTP {record['http_status']}"
    doc.scope.out_of_scope = "\n".join(f"{c['name']} · {c['evidence']}" for c in record["checks"]
                                       if c["state"] in {"제외", "미점검"})
