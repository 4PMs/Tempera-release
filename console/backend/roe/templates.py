"""RoE templates the console's people keep themselves: a RoE saved as a starting point, listed, renamed and deleted.

The ones that ship with the console are in the front end and cannot be changed; these are the ones added on top. They live in the state
database's settings table as one JSON list, so no new table is needed, and they belong to the console, not to a person or an environment.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

SETTING_KEY = "roe_templates"
MAX_TEMPLATES = 100
MAX_FORM_BYTES = 200_000
# What a template does not carry: the environment is the new RoE's own to choose.
DROPPED = ("environment_id",)


class TemplateError(ValueError):
    """The template could not be saved as given."""


def _clean_form(form: Any) -> dict[str, Any]:
    if not isinstance(form, dict):
        raise TemplateError("a template needs a policy")
    if not isinstance(form.get("scope_rules"), list) or not isinstance(form.get("action_rules"), list):
        raise TemplateError("a template needs scope_rules and action_rules")
    if len(json.dumps(form, ensure_ascii=False)) > MAX_FORM_BYTES:
        raise TemplateError("the policy is too large for a template")
    return {key: value for key, value in form.items() if key not in DROPPED}


def _name(value: str) -> str:
    name = " ".join(str(value).split())
    if not name:
        raise TemplateError("a template needs a name")
    return name[:120]


class RoeTemplates:
    def __init__(self, store) -> None:
        self.store = store

    def _all(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.store.get_setting(SETTING_KEY, "[]") or "[]")
        except ValueError:
            return []
        return [item for item in data if isinstance(item, dict) and item.get("id")]

    def _write(self, items: list[dict[str, Any]]) -> None:
        self.store.set_setting(SETTING_KEY, json.dumps(items, ensure_ascii=False))

    def list(self) -> list[dict[str, Any]]:
        return sorted(self._all(), key=lambda item: item.get("created_at", ""), reverse=True)

    def create(self, name: str, industry: str, form: Any) -> dict[str, Any]:
        items = self._all()
        if len(items) >= MAX_TEMPLATES:
            raise TemplateError(f"at most {MAX_TEMPLATES} templates")
        item = {"id": uuid.uuid4().hex, "name": _name(name), "industry": " ".join(str(industry).split())[:40], "form": _clean_form(form), "created_at": datetime.now(timezone.utc).isoformat()}
        self._write([*items, item])
        return item

    def rename(self, template_id: str, name: str, industry: str | None) -> dict[str, Any] | None:
        items = self._all()
        for item in items:
            if item["id"] == template_id:
                item["name"] = _name(name)
                if industry is not None:
                    item["industry"] = " ".join(str(industry).split())[:40]
                self._write(items)
                return item
        return None

    def delete(self, template_id: str) -> bool:
        items = self._all()
        kept = [item for item in items if item["id"] != template_id]
        if len(kept) == len(items):
            return False
        self._write(kept)
        return True
