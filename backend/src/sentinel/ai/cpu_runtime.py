"""Phase 35: run llama.cpp's llama-server.exe on 127.0.0.1 as a child of the API.

One process serves the chat model on code_llm_port; a second, when an embedding file is configured, serves
embeddings on code_llm_port + 1. Both start only from files verified against manifest.json, and never when
code_llm_runtime is "none" (a site that does not allow llama.cpp). They stop with the API.
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from sentinel.ai.cpu_files import SERVER, model_dir, verify
from sentinel.config.settings import Settings

logger = logging.getLogger(__name__)
_READY_CACHE_SECONDS = 5.0


@dataclass
class _Process:
    role: str
    port: int
    popen: subprocess.Popen[bytes] | None = None
    started: float = 0.0
    lines: deque[str] = field(default_factory=lambda: deque(maxlen=40))
    ready_at: float = 0.0
    ready: bool = False


def default_threads() -> int:
    cores = os.cpu_count() or 2
    return max(1, cores - 1)


def server_arguments(settings: Settings, role: str) -> list[str]:
    """The llama-server command line. Only options present in every recent llama.cpp release are used."""
    folder = model_dir(settings)
    threads = settings.code_llm_threads or default_threads()
    if role == "chat":
        return [
            str(folder / SERVER), "-m", str(folder / settings.code_llm_model_file),
            "--host", "127.0.0.1", "--port", str(settings.code_llm_port),
            "-c", str(settings.code_llm_context), "-t", str(threads),
        ]
    return [
        str(folder / SERVER), "-m", str(folder / settings.code_llm_embed_file),
        "--host", "127.0.0.1", "--port", str(settings.code_llm_port + 1),
        "--embedding", "-c", "2048", "-b", "2048", "-ub", "2048", "-t", str(threads),
    ]


class CpuRuntime:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._processes: dict[str, _Process] = {}
        self.last_error = ""

    # ---- control -------------------------------------------------------------------------------------------
    def start(self, settings: Settings, *, hash_files: bool = True) -> dict[str, Any]:
        if settings.local_llm != "code":
            raise RuntimeError("LOCAL_LLM is not code, so the CPU model is not used.")
        if settings.code_llm_runtime == "none":
            raise RuntimeError("CODE_LLM_RUNTIME is none: starting a model program is not allowed here.")
        # Files were hashed when imported; the start-up check compares sizes so the API is not delayed.
        files = verify(settings, hash_files=hash_files)
        ready = files.get("ready", {})
        if not ready.get("runtime") or not ready.get("model"):
            raise RuntimeError("The llama.cpp program or the model file is missing or not verified. Import the files first.")
        roles = ["chat"] + (["embed"] if ready.get("embed") else [])
        with self._lock:
            self.last_error = ""
            for role in roles:
                current = self._processes.get(role)
                if current and current.popen and current.popen.poll() is None:
                    continue
                port = settings.code_llm_port + (1 if role == "embed" else 0)
                self._processes[role] = self._spawn(settings, role, port)
        return self.status(settings)

    def _spawn(self, settings: Settings, role: str, port: int) -> _Process:
        arguments = server_arguments(settings, role)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        popen = subprocess.Popen(
            arguments, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            cwd=str(Path(arguments[0]).parent), creationflags=flags,
        )
        process = _Process(role, port, popen, time.time())
        threading.Thread(target=self._drain, args=(process,), daemon=True).start()
        logger.info("Started the CPU model (%s) on 127.0.0.1:%s, process %s", role, port, popen.pid)
        return process

    @staticmethod
    def _drain(process: _Process) -> None:
        popen = process.popen
        if popen is None or popen.stdout is None:
            return
        for raw in popen.stdout:
            process.lines.append(raw.decode("utf-8", "replace").rstrip()[:300])

    def stop(self) -> None:
        with self._lock:
            for process in self._processes.values():
                popen = process.popen
                if popen and popen.poll() is None:
                    popen.terminate()
                    try:
                        popen.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        popen.kill()
            self._processes.clear()

    # ---- state ---------------------------------------------------------------------------------------------
    def running(self, role: str = "chat") -> bool:
        process = self._processes.get(role)
        return bool(process and process.popen and process.popen.poll() is None)

    def ready(self, role: str = "chat") -> bool:
        """The program answers /health. Cached for a few seconds, so callers may ask on every question."""
        process = self._processes.get(role)
        if not process or not process.popen or process.popen.poll() is not None:
            return False
        now = time.time()
        if now - process.ready_at < _READY_CACHE_SECONDS:
            return process.ready
        try:
            response = httpx.get(f"http://127.0.0.1:{process.port}/health", timeout=1.5, trust_env=False)
            process.ready = response.status_code == 200
        except httpx.HTTPError:
            process.ready = False
        process.ready_at = now
        return process.ready

    def base_url(self, settings: Settings, role: str = "chat") -> str:
        return f"http://127.0.0.1:{settings.code_llm_port + (1 if role == 'embed' else 0)}"

    def status(self, settings: Settings) -> dict[str, Any]:
        roles: dict[str, Any] = {}
        for role, process in self._processes.items():
            popen = process.popen
            code = popen.poll() if popen else None
            roles[role] = {
                "port": process.port,
                "pid": popen.pid if popen else None,
                "running": popen is not None and code is None,
                "exit_code": code,
                "ready": self.ready(role),
                "uptime_seconds": int(time.time() - process.started) if code is None else 0,
                "memory_mb": _memory_mb(popen.pid) if popen and code is None else None,
                "last_lines": list(process.lines)[-12:],
            }
        return {
            "local_llm": settings.local_llm,
            "runtime": settings.code_llm_runtime,
            "model_file": settings.code_llm_model_file,
            "embed_file": settings.code_llm_embed_file,
            "threads": settings.code_llm_threads or default_threads(),
            "context": settings.code_llm_context,
            "answer_seconds": settings.code_llm_answer_seconds,
            "processes": roles,
            "last_error": self.last_error,
        }

    def autostart(self, settings: Settings) -> None:
        if settings.local_llm != "code" or settings.code_llm_runtime == "none" or not settings.code_llm_autostart:
            return
        def run() -> None:
            try:
                self.start(settings, hash_files=False)
            except (RuntimeError, OSError) as exc:
                self.last_error = str(exc)
                logger.info("The CPU model was not started: %s", exc)

        threading.Thread(target=run, daemon=True).start()


def _memory_mb(pid: int) -> int | None:
    """Working set of a process on Windows (no extra package). None elsewhere."""
    if sys.platform != "win32":
        return None

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    handle = windll.kernel32.OpenProcess(0x1000 | 0x0010, False, pid)  # QUERY_LIMITED_INFORMATION | VM_READ
    if not handle:
        return None
    try:
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        if windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return int(counters.WorkingSetSize // (1024 * 1024))
        return None
    finally:
        windll.kernel32.CloseHandle(handle)


RUNTIME = CpuRuntime()
