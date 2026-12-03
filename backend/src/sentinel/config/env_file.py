"""Phase 34: update keys in a .env file in place.

Used by the Admin "Application database" panel and by postgres_local/app_db_tool.py. Other lines, comments and
their order are kept. A timestamped copy of the old file is written first. Values are never logged.
"""

from __future__ import annotations

import codecs
import re
import shutil
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"
_KEY = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_SAFE = re.compile(r"^[A-Za-z0-9_./:@%+=,\-]*$")


class EnvFileError(Exception):
    """The .env file cannot be read or written."""


def _quoted(value: str) -> str:
    if "\n" in value or "\r" in value:
        raise EnvFileError("A setting value cannot span lines.")
    if _SAFE.match(value):
        return value
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def update_env_file(updates: Mapping[str, str], path: Path = ROOT_ENV, *, backup: bool = True) -> Path | None:
    """Set each key to its value. Existing keys are replaced where they stand; new keys are appended.

    Returns the backup path, or None when there was no file to back up.
    """
    for key in updates:
        if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", key):
            raise EnvFileError("Setting names are upper-case letters, digits and underscores.")
    try:
        raw = path.read_bytes() if path.exists() else b""
        # A .env saved by Windows PowerShell may start with a byte-order mark; keep it, but match keys without it.
        bom = raw.startswith(codecs.BOM_UTF8)
        original = raw.decode("utf-8-sig")
    except OSError as exc:
        raise EnvFileError(f"The settings file cannot be read ({type(exc).__name__}).") from exc
    newline = "\r\n" if "\r\n" in original else "\n"
    lines = original.splitlines()
    pending = dict(updates)
    for index, line in enumerate(lines):
        match = _KEY.match(line)
        if match and match.group(1) in pending:
            key = match.group(1)
            lines[index] = f"{key}={_quoted(pending.pop(key))}"
    if pending:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend(f"{key}={_quoted(value)}" for key, value in pending.items())
    copy: Path | None = None
    try:
        if backup and path.exists():
            copy = path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
            shutil.copy2(path, copy)
        path.write_bytes((codecs.BOM_UTF8 if bom else b"") + (newline.join(lines) + newline).encode("utf-8"))
    except OSError as exc:
        raise EnvFileError(f"The settings file cannot be written ({type(exc).__name__}).") from exc
    return copy


def read_env_value(key: str, path: Path = ROOT_ENV) -> str | None:
    """The raw value of one key, without quotes, or None. Used by scripts that must not load every setting."""
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = _KEY.match(line)
        if match and match.group(1) == key:
            value = line.split("=", 1)[1].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
            return value
    return None
