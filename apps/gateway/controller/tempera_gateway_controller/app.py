from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .auth_profiles import KINDS, NAME as PROFILE_NAME, ProfileError
from .service import ActiveSessionLimit, ConflictError, GatewayController


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    upstream: str
    target_mode: Literal["managed", "custom"] = "managed"
    scenario: str | None = None
    interface: str | None = None
    bpf: str | None = None
    max_requests_per_second: float | None = Field(default=None, gt=0, le=1000)
    # Extra origins the operator put in scope beside the primary upstream (an evaluator, for example).
    allowed_origins: list[str] | None = Field(default=None, max_length=8)
    # Keep cookies per origin for the session so a login can be followed by an authenticated request.
    session_cookies: bool = False
    # The name of a stored credential profile; the secret itself never travels with a session request.
    auth_profile: str | None = Field(default=None, pattern=PROFILE_NAME.pattern)


class AuthProfileWrite(BaseModel):
    """What is sent to store a credential. It is accepted and never returned."""
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    kind: Literal["bearer", "cookie", "basic", "header"]
    token: str | None = Field(default=None, repr=False)
    cookie: str | None = Field(default=None, repr=False)
    username: str | None = Field(default=None, repr=False)
    password: str | None = Field(default=None, repr=False)
    header_name: str | None = None
    value: str | None = Field(default=None, repr=False)


class BlockPathRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=2, max_length=2048)

    @field_validator("path")
    @classmethod
    def valid_path(cls, value: str) -> str:
        if (not value.startswith("/") or value.startswith("//")
                or any(char in value for char in "?#\\") or ".." in value.split("/")):
            raise ValueError("path must be an absolute URL path without query or traversal")
        return value

def create_app(controller: GatewayController, *, default_interface: str,
               default_bpf: str) -> FastAPI:
    app = FastAPI(title="Tempera Gateway Controller", version="0.1.0")

    @app.exception_handler(RequestValidationError)
    async def validation_failed(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # The default answer repeats what was sent in each error. A rejected request may have carried a credential, so only where and why is given.
        return JSONResponse(status_code=422, content={"detail": [{"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]} for error in exc.errors()]})

    @app.get("/api/status")
    def api_status() -> dict[str, Any]:
        return controller.health()

    @app.post("/api/observer/sessions", status_code=status.HTTP_201_CREATED)
    def create_session(request: SessionRequest) -> dict[str, Any]:
        payload = request.model_dump(exclude_none=True)
        payload.setdefault("interface", default_interface)
        payload.setdefault("bpf", default_bpf)
        try:
            return controller.create_session(payload)
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ActiveSessionLimit as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=503, detail="observer session startup failed") from exc

    @app.get("/api/auth-profiles")
    def list_auth_profiles() -> dict[str, Any]:
        """Which credentials can be chosen for a Run: names and kinds, never values."""
        return {"profiles": controller.auth_profiles.list() if controller.auth_profiles else [], "kinds": list(KINDS)}

    @app.put("/api/auth-profiles/{name}")
    def put_auth_profile(name: str, body: AuthProfileWrite) -> dict[str, Any]:
        if controller.auth_profiles is None:
            raise HTTPException(status_code=503, detail="auth profiles are not configured")
        try:
            return controller.auth_profiles.put(name, body.kind, body.model_dump(exclude={"kind"}, exclude_none=True))
        except ProfileError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/auth-profiles/{name}")
    def delete_auth_profile(name: str) -> dict[str, Any]:
        if controller.auth_profiles is None or not controller.auth_profiles.delete(name):
            raise HTTPException(status_code=404, detail="profile not found")
        return {"name": name, "deleted": True}

    @app.get("/api/observer/sessions/{run_id}")
    def get_session(run_id: str) -> dict[str, Any]:
        try:
            return controller.get_session(run_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="session not found") from exc

    @app.post("/api/observer/sessions/{run_id}/blocked-paths")
    def block_session_path(run_id: str, body: BlockPathRequest) -> dict[str, Any]:
        try:
            return controller.block_path(run_id, body.path)
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="session not found") from exc

    @app.post("/api/observer/sessions/{run_id}/finalize")
    def finalize_session(run_id: str) -> dict[str, Any]:
        try:
            return controller.finalize_session(run_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="session not found") from exc

    @app.post("/api/observer/sessions/{run_id}/abort")
    def abort_session(run_id: str) -> dict[str, Any]:
        return finalize_session(run_id)

    @app.delete("/api/observer/sessions/{run_id}")
    def delete_invalid_evidence(run_id: str) -> dict[str, Any]:
        try:
            return controller.delete_invalid_evidence(run_id)
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return app

