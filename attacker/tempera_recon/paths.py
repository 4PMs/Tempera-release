"""Preflight trusted local paths without resolving links or opening mapped drives.

The directory tree must remain under operator control between check and open.
On POSIX the operator must also ensure that the filesystem itself is local.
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


def _drive_target(drive):
    # Query the local DOS namespace, not the root directory of a possibly remote drive.
    buf = ctypes.create_unicode_buffer(32768)
    if not _kernel.QueryDosDeviceW(drive, buf, len(buf)):
        raise ctypes.WinError(ctypes.get_last_error())
    return buf.value


def _redirected(path):
    if os.name != "nt":
        return stat.S_ISLNK(path.lstat().st_mode)
    attrs = _kernel.GetFileAttributesW(str(path))
    if attrs == 0xFFFFFFFF:
        raise ctypes.WinError(ctypes.get_last_error())
    return bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)


_DEVICE = re.compile(
    r"CON|CONIN\$|CONOUT\$|AUX|NUL|PRN|(?:COM|LPT)[0-9¹²³]", re.IGNORECASE
)


def _lexical(value):
    raw = os.fspath(value)
    name = raw.replace("\\", "/")
    if not name or "\x00" in name or name.startswith("//") or raw.startswith("\\"):
        raise ValueError("expected a local filesystem path, not a share or device")
    if re.match(r"^[A-Za-z][\w+.-]*:", name) and not (
        os.name == "nt" and re.match(r"^[A-Za-z]:/", name)
    ):
        raise ValueError("expected a local path, not a URI or drive-relative name")
    path = Path(raw)
    if ".." in path.parts:
        raise ValueError("local path may not contain parent traversal")
    if os.name == "nt":
        if path.anchor and not (
            path.is_absolute() and re.fullmatch(r"[A-Za-z]:", path.drive)
        ):
            raise ValueError("expected an unambiguous local drive")
        for part in path.parts[1:] if path.anchor else path.parts:
            if (
                part.endswith((" ", "."))
                or re.search(r'[<>:"|?*\x00-\x1f]', part)
                or _DEVICE.fullmatch(part.partition(".")[0].rstrip(" "))
            ):
                raise ValueError("reserved or ambiguous local path")
    return path


def local_path(value: str | Path) -> Path:
    path = _lexical(value)
    if not path.is_absolute():
        path = _lexical(Path.cwd()) / path
    try:
        if os.name == "nt" and not re.fullmatch(
            r"\\Device\\HarddiskVolume[0-9]+", _drive_target(path.drive), re.IGNORECASE
        ):
            raise ValueError("expected a directly mapped local disk volume")
        for component in (*reversed(path.parents), path):
            try:
                if _redirected(component):
                    raise ValueError("local path traverses a link or reparse point")
            except FileNotFoundError:
                if component == Path(path.anchor):
                    raise
                break  # A missing suffix cannot yet contain any links.
    except OSError as exc:
        raise ValueError("could not verify local filesystem path") from exc
    return path


def local_database(value: str | Path) -> Path:
    path = local_path(value)
    for suffix in ("-journal", "-wal", "-shm"):
        local_path(path.with_name(path.name + suffix))
    return path
