"""Phase 35: the CPU model's files. They are copied onto the target by hand (no internet) and checked here.

manifest.json is written by llm_local/Prepare-CpuModel.ps1 on the computer that downloaded the files:

    {"created": "...", "files": [{"name": "llama.cpp/llama-server.exe", "role": "runtime", "size": 123,
      "sha256": "...", "source": "https://..."}, ...]}

Roles: runtime (the llama.cpp program and its DLLs), model (chat GGUF), embed (embedding GGUF). A file is used
only when its SHA-256 matches the manifest. Names are relative paths inside code_llm_dir; nothing outside it is
written.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from sentinel.config.settings import Settings

ROOT = Path(__file__).resolve().parents[4]
MANIFEST = "manifest.json"
SERVER = "llama.cpp/llama-server.exe"
_CHUNK = 4 * 1024 * 1024


class ModelFilesError(Exception):
    """A manifest or a file is not acceptable."""


@dataclass
class FileState:
    name: str
    role: str
    size: int
    state: str  # verified, missing, wrong_size, wrong_hash, unchecked
    expected: str = ""


@dataclass
class ImportProgress:
    state: str = "idle"  # idle, running, done, failed
    message: str = ""
    current: str = ""
    copied_bytes: int = 0
    total_bytes: int = 0
    started: float = 0.0
    finished: float = 0.0
    files: list[dict[str, Any]] = field(default_factory=list)


def model_dir(settings: Settings) -> Path:
    path = Path(settings.code_llm_dir)
    return path if path.is_absolute() else ROOT / path


def _safe_name(name: str) -> PurePosixPath:
    relative = PurePosixPath(name.replace("\\", "/"))
    if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise ModelFilesError(f"The manifest names a file outside the model folder: {name!r}")
    if ":" in relative.parts[0]:
        raise ModelFilesError(f"The manifest names a drive path: {name!r}")
    return relative


def read_manifest(folder: Path) -> list[dict[str, Any]]:
    path = folder / MANIFEST
    if not path.is_file():
        raise ModelFilesError(f"No {MANIFEST} in {folder}. Run llm_local\\Prepare-CpuModel.ps1 on a computer with internet.")
    try:
        # utf-8-sig: Windows PowerShell 5.1 writes UTF-8 with a byte-order mark.
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ModelFilesError(f"{MANIFEST} cannot be read ({type(exc).__name__}).") from exc
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, list) or not files:
        raise ModelFilesError(f"{MANIFEST} lists no files.")
    checked: list[dict[str, Any]] = []
    for item in files:
        if not isinstance(item, dict):
            raise ModelFilesError(f"{MANIFEST} has an entry that is not an object.")
        name = str(item.get("name") or "")
        digest = str(item.get("sha256") or "").lower()
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise ModelFilesError(f"{MANIFEST}: {name} has no valid SHA-256.")
        checked.append({
            "name": str(_safe_name(name)), "role": str(item.get("role") or "runtime"),
            "size": int(item.get("size") or 0), "sha256": digest, "source": str(item.get("source") or ""),
        })
    return checked


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def verify(settings: Settings, *, hash_files: bool = True) -> dict[str, Any]:
    """Every manifest file present with its size and (when asked) its SHA-256. Also says which roles are usable."""
    folder = model_dir(settings)
    try:
        entries = read_manifest(folder)
    except ModelFilesError as exc:
        return {"folder": str(folder), "manifest": False, "message": str(exc), "files": [], "ready": {}}
    states: list[FileState] = []
    for entry in entries:
        path = folder / entry["name"]
        if not path.is_file():
            state = "missing"
        elif entry["size"] and path.stat().st_size != entry["size"]:
            state = "wrong_size"
        elif not hash_files:
            state = "unchecked"
        else:
            state = "verified" if sha256(path) == entry["sha256"] else "wrong_hash"
        states.append(FileState(entry["name"], entry["role"], entry["size"], state, entry["sha256"]))
    good = {"verified", "unchecked"}
    runtime_ok = any(item.name == SERVER for item in states) and all(
        item.state in good for item in states if item.role == "runtime"
    )
    names = {item.name: item for item in states}

    def usable(file_name: str) -> bool:
        if not file_name:
            return False
        parts = [item for name, item in names.items() if name == file_name or _part_of(name, file_name)]
        return bool(parts) and all(item.state in good for item in parts)

    ready = {
        "runtime": runtime_ok,
        "model": usable(settings.code_llm_model_file),
        "embed": usable(settings.code_llm_embed_file),
    }
    problems = [item for item in states if item.state not in good]
    message = "All files verified." if not problems else f"{len(problems)} file(s) missing or different from the manifest."
    return {
        "folder": str(folder), "manifest": True, "message": message, "hashed": hash_files,
        "files": [asdict(item) for item in states], "ready": ready,
    }


def _part_of(name: str, first: str) -> bool:
    """A split GGUF (name-00001-of-00002.gguf): the other parts belong to the first."""
    stem = first.rsplit("-00001-of-", 1)
    return len(stem) == 2 and name.startswith(stem[0] + "-0") and name.endswith(".gguf")


class Importer:
    """Copies the files listed in a manifest from a folder (USB stick, share) into code_llm_dir, then checks them."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.progress = ImportProgress()

    def status(self) -> dict[str, Any]:
        return asdict(self.progress)

    def start(self, settings: Settings, source: str) -> dict[str, Any]:
        folder = Path(source.strip().strip('"'))
        if not folder.is_absolute():
            raise ModelFilesError("Give the full path of the folder that holds manifest.json.")
        if not folder.is_dir():
            raise ModelFilesError(f"The folder {folder} does not exist or cannot be read.")
        entries = read_manifest(folder)
        target = model_dir(settings)
        if folder.resolve() == target.resolve():
            raise ModelFilesError("That is already the model folder. Use Check files instead.")
        with self._lock:
            if self.progress.state == "running":
                raise ModelFilesError("An import is already running.")
            self.progress = ImportProgress(
                state="running", message="Copying.", started=time.time(),
                total_bytes=sum(int(item["size"]) for item in entries),
            )
        thread = threading.Thread(target=self._run, args=(folder, target, entries), daemon=True)
        thread.start()
        return self.status()

    def _run(self, folder: Path, target: Path, entries: list[dict[str, Any]]) -> None:
        progress = self.progress
        try:
            target.mkdir(parents=True, exist_ok=True)
            for entry in entries:
                source = folder / entry["name"]
                destination = target / entry["name"]
                progress.current = entry["name"]
                if not source.is_file():
                    raise ModelFilesError(f"{entry['name']} is listed in the manifest but not in the folder.")
                destination.parent.mkdir(parents=True, exist_ok=True)
                partial = destination.with_name(destination.name + ".partial")
                digest = hashlib.sha256()
                with source.open("rb") as reader, partial.open("wb") as writer:
                    while chunk := reader.read(_CHUNK):
                        writer.write(chunk)
                        digest.update(chunk)
                        progress.copied_bytes += len(chunk)
                if digest.hexdigest() != entry["sha256"]:
                    partial.unlink(missing_ok=True)
                    raise ModelFilesError(f"{entry['name']}: SHA-256 differs from the manifest. The copy was removed.")
                partial.replace(destination)
                progress.files.append({"name": entry["name"], "state": "verified"})
            shutil.copy2(folder / MANIFEST, target / MANIFEST)
            progress.state, progress.message = "done", f"{len(entries)} file(s) copied and verified."
        except (ModelFilesError, OSError) as exc:
            progress.state = "failed"
            progress.message = str(exc) if isinstance(exc, ModelFilesError) else f"Copy failed ({type(exc).__name__}: {exc})."
        finally:
            progress.current = ""
            progress.finished = time.time()


IMPORTER = Importer()
