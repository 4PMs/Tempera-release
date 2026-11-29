"""Loopback-only authenticated read API for persisted ARTEX task runs."""
from __future__ import annotations

import hmac
import json
import re
import sqlite3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tempera.agent.runner import load_assessment_config_ref, show_assessment

_RUN_ID = re.compile(r"[0-9a-f]{32}\Z")
_PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'">
<title>Tempera 작업</title><link rel="stylesheet" href="/app.css">
<main><h1>Tempera 작업</h1><label>API 토큰 <input id="token" type="password" autocomplete="off"></label>
<label>Assessment 설정 경로 <input id="config" type="text"></label>
<button id="create">작업 생성</button><button id="load">작업 불러오기</button>
<label>run ID <input id="run" type="text"></label><label>Finding ID <input id="finding" type="number" min="1"></label>
<button id="cases">방어 사례</button><button id="closed">Closed-loop</button><button id="report">방어 보고서</button>
<p id="error" role="alert"></p>
<ul id="tasks"></ul><pre id="detail"></pre></main><script src="/app.js"></script></html>"""
_STYLE = "body{font:16px system-ui;max-width:70rem;margin:2rem auto;padding:0 1rem}button{margin:1rem}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f5f5;padding:1rem}li{margin:.5rem 0}"
_SCRIPT = """const token=document.getElementById('token');
const error=document.getElementById('error');const list=document.getElementById('tasks');
const detail=document.getElementById('detail');
async function get(path){const r=await fetch(path,{headers:{Authorization:'Bearer '+token.value}});
if(!r.ok)throw Error('요청에 실패했습니다 (HTTP '+r.status+')');return r.json()}
async function post(path,data){const r=await fetch(path,{method:'POST',headers:{Authorization:'Bearer '+token.value,
'Content-Type':'application/json'},body:JSON.stringify(data)});
if(!r.ok)throw Error('요청에 실패했습니다 (HTTP '+r.status+')');return r.json()}
document.getElementById('create').onclick=async()=>{error.textContent='';try{
detail.textContent=JSON.stringify(await post('/api/tasks',{config_path:document.getElementById('config').value}),null,2);
document.getElementById('load').click()}catch(e){error.textContent=e.message}};
document.getElementById('load').onclick=async()=>{error.textContent='';list.replaceChildren();detail.textContent='';
try{const data=await get('/api/tasks');for(const item of data.tasks){const li=document.createElement('li');
const button=document.createElement('button');button.textContent=item.run_id+' · '+item.status;
button.onclick=async()=>{try{detail.textContent=JSON.stringify(await get('/api/tasks/'+item.run_id),null,2)}
catch(e){error.textContent=e.message}};li.append(button);
for(const action of ['pause','resume']){const control=document.createElement('button');control.textContent=action;
control.onclick=async()=>{try{detail.textContent=JSON.stringify(await post('/api/tasks/'+item.run_id+'/control',{action}),null,2);
document.getElementById('load').click()}catch(e){error.textContent=e.message}};li.append(control)}list.append(li)}}
catch(e){error.textContent=e.message}};
async function loadDefense(kind){error.textContent='';try{
const run=document.getElementById('run').value.trim(), finding=document.getElementById('finding').value;
if(!run||!finding)throw Error('run ID와 Finding ID를 입력하세요');
const suffix=kind==='cases'?'':('/'+kind);
detail.textContent=JSON.stringify(await get('/api/tasks/'+encodeURIComponent(run)+'/findings/'+encodeURIComponent(finding)+suffix),null,2);
}catch(e){error.textContent=e.message}}
document.getElementById('cases').onclick=()=>loadDefense('cases');
document.getElementById('closed').onclick=()=>loadDefense('closed-loop');
document.getElementById('report').onclick=()=>loadDefense('defense-report');"""


def make_server(workspace: Path, token: str, *, host: str = "127.0.0.1",
                port: int = 8765) -> ThreadingHTTPServer:
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise ValueError("the ARTEX API currently binds only to loopback")
    if not isinstance(token, str) or len(token) < 24:
        raise ValueError("API token must contain at least 24 characters")
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("invalid API port")
    workspace = Path(workspace).resolve()

    def primary_task(directory: Path) -> dict:
        if (directory / "run.json").is_file():
            return show_assessment(directory, load_assessment_config_ref(directory)["task_id"])
        return show_assessment(directory)

    class Handler(BaseHTTPRequestHandler):
        server_version = "TemperaAPI/0.1"

        def log_message(self, format, *args):
            return  # Request paths may contain sensitive values.

        def _send(self, code: int, data: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(data)

        def _json(self, code: int, value) -> None:
            self._send(code, json.dumps(value, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def _authorized(self) -> bool:
            expected = "Bearer " + token
            supplied = self.headers.get("Authorization", "")
            if not hmac.compare_digest(supplied, expected):
                self._json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
                return False
            return True

        def _body(self) -> dict:
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                raise ValueError("JSON content type is required")
            try:
                size = int(self.headers.get("Content-Length", ""))
            except ValueError:
                raise ValueError("request length is required") from None
            if not 1 <= size <= 32 * 1024:
                raise ValueError("request body exceeds limit")
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError("request body is incomplete")
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise TypeError("JSON object is required")
            return value

        def _run_dir(self, run_id: str) -> Path:
            if not _RUN_ID.fullmatch(run_id):
                raise ValueError("invalid run ID")
            directory = workspace / "runs" / run_id
            if directory.is_symlink() or not directory.is_dir():
                raise ValueError("run not found")
            return directory

        def do_GET(self):
            if self.path == "/":
                self._send(200, _PAGE.encode(), "text/html; charset=utf-8")
                return
            if self.path == "/app.css":
                self._send(200, _STYLE.encode(), "text/css; charset=utf-8")
                return
            if self.path == "/app.js":
                self._send(200, _SCRIPT.encode(), "text/javascript; charset=utf-8")
                return
            if self.path == "/health":
                self._json(200, {"status": "ok"})
                return
            if not self.path.startswith("/api/") or not self._authorized():
                if not self.path.startswith("/api/"):
                    self._json(404, {"error": "not found"})
                return
            if self.path == "/api/tasks":
                runs = workspace / "runs"
                tasks = []
                if runs.is_dir():
                    for directory in sorted(runs.iterdir()):
                        if len(tasks) >= 200:
                            break
                        if (not _RUN_ID.fullmatch(directory.name) or directory.is_symlink()
                                or not directory.is_dir() or not (directory / "tasks.sqlite3").is_file()):
                            continue
                        try:
                            task = primary_task(directory)
                        except (OSError, ValueError, sqlite3.Error):
                            continue
                        tasks.append({"run_id": directory.name, "task_id": task["id"],
                                      "status": task["status"], "goal": task["goal"]})
                self._json(200, {"tasks": tasks})
                return
            prefix = "/api/tasks/"
            suffix_path = self.path[len(prefix):] if self.path.startswith(prefix) else ""
            run_id = suffix_path.split("/", 1)[0]
            if not _RUN_ID.fullmatch(run_id):
                self._json(404, {"error": "not found"})
                return
            directory = workspace / "runs" / run_id
            if directory.is_symlink() or not directory.is_dir():
                self._json(404, {"error": "not found"})
                return
            parts = suffix_path.split("/")
            if len(parts) == 3 and parts[1] == "findings":
                try:
                    finding_id = int(parts[2])
                    from tempera_defense.defensive_cases import list_cases

                    self._json(200, {"cases": list_cases(directory, finding_id)})
                except (OSError, ValueError, TypeError, sqlite3.Error):
                    self._json(400, {"error": "방어 사례를 조회할 수 없습니다"})
                return
            if len(parts) == 4 and parts[1] == "findings":
                try:
                    finding_id = int(parts[2])
                    if parts[3] == "defense-report":
                        from tempera_defense.report import build_report

                        self._json(200, build_report(directory, finding_id))
                    elif parts[3] == "closed-loop":
                        from tempera_defense.closed_loop_store import list_evaluations

                        self._json(200, {"evaluations": list_evaluations(directory, finding_id)})
                    else:
                        self._json(404, {"error": "not found"})
                except (OSError, ValueError, TypeError, sqlite3.Error):
                    self._json(400, {"error": "방어 검증 결과를 조회할 수 없습니다"})
                return
            try:
                self._json(200, primary_task(directory))
            except (OSError, ValueError, sqlite3.Error):
                self._json(404, {"error": "not found"})

        def do_POST(self):
            if not self.path.startswith("/api/"):
                self._json(404, {"error": "not found"})
                return
            if not self._authorized():
                return
            try:
                body = self._body()
                if self.path == "/api/tasks":
                    from tempera.agent.runner import run_assessment
                    from tempera_agent_cli.cli import _read_config, inspect_config

                    if set(body) != {"config_path"} or not isinstance(body["config_path"], str):
                        raise ValueError("config_path is required")
                    path = Path(body["config_path"])
                    if not path.is_absolute():
                        raise ValueError("config_path must be absolute")
                    config_path, config = _read_config(path)
                    summary = inspect_config(config_path)
                    if Path(config["runtime"].get("artifact_dir") or ".run_results").resolve() != workspace:
                        raise ValueError("assessment artifact_dir must equal API workspace")
                    result = run_assessment(config_path, config, summary)
                    self._json(201, result)
                    return
                if not self.path.startswith("/api/tasks/"):
                    self._json(404, {"error": "not found"})
                    return
                suffix = self.path[len("/api/tasks/"):].split("/")
                if len(suffix) != 2:
                    self._json(404, {"error": "not found"})
                    return
                directory = self._run_dir(suffix[0])
                if suffix[1] == "control":
                    from tempera.agent.control import control_task

                    if set(body) - {"action", "node_id", "kind", "text"}:
                        raise ValueError("invalid task control fields")
                    result = control_task(directory, body.get("action"), body.get("node_id"),
                                          kind=body.get("kind"), text=body.get("text"))
                elif suffix[1] == "retest":
                    from tempera.evidence.retest import start_retest

                    if set(body) - {"finding_id", "notes"}:
                        raise ValueError("invalid retest fields")
                    result = start_retest(directory, body.get("finding_id"), body.get("notes", ""))
                else:
                    self._json(404, {"error": "not found"})
                    return
                self._json(200, result)
            except (OSError, ValueError, TypeError, sqlite3.Error):
                self._json(400, {"error": "invalid request or unavailable task"})

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server
