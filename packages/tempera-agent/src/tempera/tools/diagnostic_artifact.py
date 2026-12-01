"""해시가 고정된 진단 아티팩트를 안전하게 페이지 단위로 읽는다."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from threading import Lock


_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,100}$")


class DiagnosticArtifactError(ValueError):
    """진단 아티팩트를 읽을 수 없을 때 사용하는 한국어 오류."""


@dataclass(frozen=True)
class DiagnosticArtifactPage:
    name: str
    sha256: str
    size: int
    offset: int
    next_offset: int
    has_more: bool
    content: bytes
    content_truncated: bool
    untrusted_target_data: bool = True

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "sha256": self.sha256,
            "size": self.size,
            "offset": self.offset,
            "next_offset": self.next_offset,
            "has_more": self.has_more,
            "content": self.content,
            "content_truncated": self.content_truncated,
            "untrusted_target_data": self.untrusted_target_data,
        }


class DiagnosticArtifactReader:
    def __init__(self, directory: Path, *, chunk_bytes: int = 4096,
                 max_file_bytes: int = 4 * 1024 * 1024):
        if type(chunk_bytes) is not int or chunk_bytes < 1:
            raise ValueError("아티팩트 페이지 크기는 양의 정수여야 합니다")
        if type(max_file_bytes) is not int or max_file_bytes < chunk_bytes:
            raise ValueError("아티팩트 파일 크기 한도가 올바르지 않습니다")
        self.directory = Path(directory)
        self.chunk_bytes = chunk_bytes
        self.max_file_bytes = max_file_bytes

    def read(self, name: str, *, offset: int = 0) -> DiagnosticArtifactPage:
        if (not isinstance(name, str) or not _NAME.fullmatch(name)
                or name == "run.json" or ".." in name):
            raise DiagnosticArtifactError("올바른 진단 아티팩트 파일 이름이 필요합니다")
        if type(offset) is not int or offset < 0:
            raise DiagnosticArtifactError("아티팩트 offset은 0 이상의 정수여야 합니다")

        root = self.directory.resolve()
        manifest_path = self.directory / "run.json"
        if (not self.directory.is_dir() or manifest_path.is_symlink()
                or not manifest_path.is_file()):
            raise DiagnosticArtifactError("진단 아티팩트 목록을 읽을 수 없습니다")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise DiagnosticArtifactError("진단 아티팩트 목록이 올바르지 않습니다") from exc
        if not isinstance(manifest, dict) or not isinstance(manifest.get("artifacts"), list):
            raise DiagnosticArtifactError("진단 아티팩트 목록이 올바르지 않습니다")

        item = next((value for value in manifest["artifacts"]
                     if isinstance(value, dict) and value.get("name") == name), None)
        digest = item.get("sha256") if isinstance(item, dict) else None
        size = item.get("size") if isinstance(item, dict) else None
        if (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest)
                or type(size) is not int or not 0 <= size <= self.max_file_bytes):
            raise DiagnosticArtifactError("등록된 진단 아티팩트를 찾을 수 없습니다")

        path = self.directory / name
        try:
            if path.is_symlink() or path.resolve().parent != root or not path.is_file():
                raise DiagnosticArtifactError("진단 아티팩트 파일을 열 수 없습니다")
            data = path.read_bytes()
        except DiagnosticArtifactError:
            raise
        except OSError as exc:
            raise DiagnosticArtifactError("진단 아티팩트 파일을 읽을 수 없습니다") from exc
        if (len(data) != size or len(data) > self.max_file_bytes
                or hashlib.sha256(data).hexdigest().lower() != digest.lower()):
            raise DiagnosticArtifactError("진단 아티팩트의 해시 또는 크기가 목록과 다릅니다")
        if offset > len(data) or (offset < len(data) and 0x80 <= data[offset] <= 0xBF):
            raise DiagnosticArtifactError("아티팩트 offset이 범위를 벗어났거나 UTF-8 문자 중간입니다")

        end = min(len(data), offset + self.chunk_bytes)
        while end < len(data) and end > offset and 0x80 <= data[end] <= 0xBF:
            end -= 1
        return DiagnosticArtifactPage(
            name=name, sha256=digest.lower(), size=size, offset=offset,
            next_offset=end, has_more=end < len(data), content=data[offset:end],
            content_truncated=end < len(data),
        )


class DiagnosticArtifactStore:
    """진단 결과를 저장 즉시 해시 manifest에 등록한다."""

    def __init__(self, directory: Path, *, max_file_bytes: int = 4 * 1024 * 1024):
        if type(max_file_bytes) is not int or max_file_bytes < 1:
            raise ValueError("진단 아티팩트 파일 크기 한도는 양의 정수여야 합니다")
        self.directory = Path(directory)
        self.max_file_bytes = max_file_bytes
        self._lock = Lock()

    def register(self, name: str, content: bytes) -> dict[str, object]:
        # The manifest update is a read-modify-write transaction shared by all
        # Worker slots. Serialize it so parallel workers cannot lose entries or
        # replace the same staging file.
        with self._lock:
            return self._register_locked(name, content)

    def _register_locked(self, name: str, content: bytes) -> dict[str, object]:
        if (not isinstance(name, str) or not _NAME.fullmatch(name)
                or name == "run.json" or ".." in name):
            raise DiagnosticArtifactError("올바른 진단 아티팩트 파일 이름이 필요합니다")
        if type(content) is not bytes or len(content) > self.max_file_bytes:
            raise DiagnosticArtifactError("진단 아티팩트 파일 크기 한도를 초과했습니다")
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / name
        try:
            with tempfile.NamedTemporaryFile(dir=self.directory, prefix=".artifact-",
                                             delete=False) as staged:
                staged.write(content)
                staged.flush()
                os.fsync(staged.fileno())
                staged_name = staged.name
            os.replace(staged_name, path)
            ref = {"name": name, "sha256": hashlib.sha256(content).hexdigest(),
                   "size": len(content)}
            manifest_path = self.directory / "run.json"
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise DiagnosticArtifactError("진단 실행 manifest를 읽을 수 없습니다") from exc
            if not isinstance(manifest, dict):
                raise DiagnosticArtifactError("진단 실행 manifest 형식이 올바르지 않습니다")
            artifacts = manifest.setdefault("artifacts", [])
            if not isinstance(artifacts, list):
                raise DiagnosticArtifactError("진단 실행 아티팩트 목록이 올바르지 않습니다")
            manifest["artifacts"] = [item for item in artifacts
                                     if not isinstance(item, dict) or item.get("name") != name]
            manifest["artifacts"].append(ref)
            staged_manifest = manifest_path.with_name(".run.json.tmp")
            staged_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
            os.replace(staged_manifest, manifest_path)
            return ref
        except DiagnosticArtifactError:
            raise
        except OSError as exc:
            raise DiagnosticArtifactError("진단 아티팩트를 저장할 수 없습니다") from exc
