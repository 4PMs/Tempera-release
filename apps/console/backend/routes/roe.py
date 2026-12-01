from contextlib import contextmanager
from fastapi import APIRouter, HTTPException
from ..roe import extraction
from console.contracts.models import RoeDocumentExtract
from pydantic import BaseModel, Field
from ..roe.templates import RoeTemplates, TemplateError


class Settings:
    """A settings view bound to one SQLite transaction for read-modify-write operations."""
    def __init__(self, db):
        self.db = db

    def get_setting(self, key, default):
        row = self.db.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key, value):
        self.db.execute("INSERT INTO app_settings(key,value) VALUES(?,?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key,value))

class RoeTemplateSave(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    industry: str = Field(default="", max_length=80)
    form: dict

class RoeTemplateRename(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=80)


def create_router(store):
    router = APIRouter()

    @contextmanager
    def transaction():
        with store._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            yield Settings(db)

    @router.post("/api/roe/templates", status_code=201)
    def create_roe_template(body: RoeTemplateSave):
        try:
            with transaction() as settings:
                return RoeTemplates(settings).create(body.name, body.industry, body.form)
        except TemplateError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.put("/api/roe/templates/{template_id}")
    def rename_roe_template(template_id: str, body: RoeTemplateRename):
        try:
            with transaction() as settings:
                item = RoeTemplates(settings).rename(template_id, body.name, body.industry)
        except TemplateError as exc:
            raise HTTPException(422, str(exc)) from exc
        if item is None:
            raise HTTPException(404, "template not found")
        return item

    @router.delete("/api/roe/templates/{template_id}")
    def delete_roe_template(template_id: str):
        with transaction() as settings:
            deleted = RoeTemplates(settings).delete(template_id)
        if not deleted:
            raise HTTPException(404, "template not found")
        return {"deleted": True}

    @router.post("/api/roe/extract")
    def extract_document(body: RoeDocumentExtract):
        try:
            content = extraction.decode_document(body.content_base64)
            text, parser = extraction.extract_document_text(body.filename, body.mime_type, content)
        except Exception as exc:
            # Document parsers use different exception classes for malformed containers.
            detail = str(exc) if isinstance(exc, ValueError) else "문서 형식을 확인하세요."
            raise HTTPException(422, detail) from exc
        return {**extraction.heuristic_interpretation(text, body.filename), "parser": parser,
                "method": parser + "+heuristic", "text_length": len(text), "text_preview": text[:2000]}

    return router
