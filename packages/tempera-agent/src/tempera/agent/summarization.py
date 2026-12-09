"""LLM-backed compression middleware for durable Planner archives."""
from __future__ import annotations

import inspect
import json
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile


class SummarizationMiddleware:
    """Compress old context while retaining every source identifier and digest."""

    def __init__(self, model, artifact_directory: Path | None = None, *, trigger_chars: int = 12000):
        self.model = model
        self.root = Path(artifact_directory) / "context-summaries" if artifact_directory else None
        self.trigger_chars = trigger_chars
        self.last_run: dict = {"used": False, "cache_hit": False, "fallback": False}

    def should_compress(self, archive: list[dict], estimated_chars: int) -> bool:
        return bool(self.model and archive and estimated_chars >= self.trigger_chars)

    def compress(self, kind: str, archive: list[dict], *, estimated_chars: int) -> list[dict]:
        self.last_run = {"used": False, "cache_hit": False, "fallback": False,
                         "kind": kind, "source_count": len(archive)}
        if not self.should_compress(archive, estimated_chars):
            return archive
        source_ids = [item.get("id") for item in archive]
        canonical = json.dumps({"kind": kind, "items": archive}, ensure_ascii=False,
                               sort_keys=True, separators=(",", ":"))
        digest = sha256(canonical.encode("utf-8")).hexdigest()
        if self.root is not None:
            self.root.mkdir(parents=True, exist_ok=True)
            cached = self.root / f"{kind}-{digest}.json"
            try:
                payload = json.loads(cached.read_text(encoding="utf-8"))
                if payload.get("source_ids") == source_ids and isinstance(payload.get("summary"), str):
                    self.last_run.update({"used": True, "cache_hit": True, "digest": digest})
                    return [self._entry(kind, source_ids, payload["summary"], digest)]
            except (OSError, ValueError, UnicodeError):
                pass
        prompt = json.dumps({"kind": kind, "items": archive,
                             "instruction": "Compress these durable records for a future planner. Preserve facts, blockers, next useful actions, and uncertainty. Do not invent."},
                            ensure_ascii=False)
        try:
            kwargs = {"system_prompt": "You are a security assessment context summarizer. Return exactly JSON with keys summary and unresolved.",
                      "user_prompt": prompt, "max_tokens": 900, "temperature": 0}
            parameters = inspect.signature(self.model.generate).parameters
            if "tools" in parameters:
                kwargs["tools"] = ()
            # With reasoning on, the fixed 900-token completion budget goes entirely to the
            # model's internal thinking and never leaves room for the summary itself.
            if "thinking" in parameters:
                kwargs["thinking"] = False
            response = self.model.generate(**kwargs)
            parsed = json.loads(getattr(response, "content", ""))
            summary = parsed.get("summary") if isinstance(parsed, dict) else None
            unresolved = parsed.get("unresolved", []) if isinstance(parsed, dict) else []
            if not isinstance(summary, str) or not summary.strip() or not isinstance(unresolved, list):
                raise ValueError("invalid summarization response")
            summary = summary.strip()
            if unresolved:
                summary += " Unresolved: " + "; ".join(str(item)[:240] for item in unresolved[:8])
        except Exception:  # noqa: BLE001 - context compression must never stop execution.
            summary = self._fallback(kind, archive)
            self.last_run["fallback"] = True
        self.last_run.update({"used": True, "digest": digest})
        if self.root is not None:
            self._persist(self.root / f"{kind}-{digest}.json",
                          {"kind": kind, "source_ids": source_ids, "summary": summary, "digest": digest})
        return [self._entry(kind, source_ids, summary, digest)]

    @staticmethod
    def _entry(kind: str, source_ids: list, summary: str, digest: str) -> dict:
        return {"id": f"summary:{kind}:{digest[:16]}", "source_ids": source_ids,
                "summary": summary, "compressed": True, "source_digest": digest}

    @staticmethod
    def _fallback(kind: str, archive: list[dict]) -> str:
        return f"Archived {kind}: " + " | ".join(
            f"{item.get('id')}: {str(item.get('summary', ''))[:240]}" for item in archive
        )

    @staticmethod
    def _persist(path: Path, payload: dict) -> None:
        with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False, indent=2)
        temporary.replace(path)
