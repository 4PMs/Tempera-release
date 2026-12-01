"""Preflight assessment outputs in an operator-controlled directory tree.

Never resolve a link to decide whether it is safe. This is a pathname check,
not protection against concurrent replacement of a checked name or mount.
"""

import os
import re
import stat
from pathlib import Path

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.QueryDosDeviceW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    _kernel.QueryDosDeviceW.restype = wintypes.DWORD
    _kernel.GetFileAttributesW.argtypes = [wintypes.LPCWSTR]
    _kernel.GetFileAttributesW.restype = wintypes.DWORD


def _drive_target(drive: str) -> str:
    # Local DOS device namespace lookup only. Never open a drive root to test
    # a mapping (including a disconnected mapping). First string is current.
    buf = ctypes.create_unicode_buffer(32768)
    if not _kernel.QueryDosDeviceW(drive, buf, len(buf)):
        raise ctypes.WinError(ctypes.get_last_error())
    return buf.value


def _redirected(path: Path) -> bool:
    if os.name != "nt":
        return stat.S_ISLNK(path.lstat().st_mode)
    # lstat on Windows can follow non-name-surrogate reparse points. Inspect
    # the attributes of the entry instead, including junctions/placeholders.
    attrs = _kernel.GetFileAttributesW(str(path))
    if attrs == 0xFFFFFFFF:
        raise ctypes.WinError(ctypes.get_last_error())
    return bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)


_DOS_DEVICE = re.compile(
    r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])", re.IGNORECASE
)


def _lexical(value: str | Path) -> Path:
    raw = os.fspath(value)
    win = raw.replace("/", "\\").lower()
    if (
        not raw
        or "\x00" in raw
        or raw.startswith("\\")
        or win.startswith(
            ("\\\\", "\\??\\", "\\device\\", "\\dosdevices\\", "\\global??\\")
        )
    ):
        raise ValueError("expected local output path, not a share or device")
    path = Path(raw)
    if ".." in path.parts:
        raise ValueError("local output cannot contain parent traversal")
    if os.name == "nt":
        if path.anchor and not (
            path.is_absolute() and re.fullmatch("[a-zA-Z]:", path.drive)
        ):
            raise ValueError("local output requires an unambiguous drive")
        for part in path.parts[1:] if path.anchor else path.parts:
            if (
                part.endswith((".", " "))
                or re.search(r'[<>:"|?*\x00-\x1f]', part)
                or _DOS_DEVICE.fullmatch(part.partition(".")[0].rstrip(" "))
            ):
                raise ValueError("ambiguous or reserved local output name")
    elif re.match(r"^[A-Za-z]:", raw):
        raise ValueError("non-native drive in local output path")
    return path


def local_output_path(value: str | Path) -> Path:
    """Return an absolute path, rejecting unfamiliar drives and all redirects."""
    path = _lexical(value)
    if not path.is_absolute():
        path = _lexical(Path.cwd()) / path
    try:
        if os.name == "nt" and not re.fullmatch(
            r"\\Device\\HarddiskVolume[0-9]+", _drive_target(path.drive), re.IGNORECASE
        ):
            raise ValueError("local output requires a directly mapped disk volume")
        for component in (*reversed(path.parents), path):
            try:
                if _redirected(component):
                    raise ValueError(
                        "local output cannot traverse a link or reparse point"
                    )
            except FileNotFoundError:
                if component == Path(path.anchor):
                    raise
                break  # Missing suffix can be created; no children exist to inspect.
    except OSError as exc:
        raise ValueError("could not verify local output path") from exc
    return path


def local_assessment_database(directory: Path) -> Path:
    """SQLite can open its sidecars independently of the main database."""
    path = directory / "assessment.sqlite3"
    for suffix in ("", "-journal", "-wal", "-shm"):
        local_output_path(path.with_name(path.name + suffix))
    return path
