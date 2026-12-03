"""Phase 32 quick check: how long each database tab's Oracle readings take, before and after Phase 32.

Run through Verify_Phase32_Real.ps1 -Quick. It uses the root .env (ORACLE_USERNAME, ORACLE_PASSWORD, SECRET_KEY,
TNS_ADMIN) exactly as Oracle Sentinel does, in process: no PostgreSQL, no portal, nothing stopped. Every statement is
one of the fixed read-only readings the tabs already use; nothing in Oracle changes. Only names and times are printed.

For each reading it times three calls:
  before  the pool switched off: one logon per call (how the portal behaved before Phase 32)
  first   the pool switched on, first call (opens the pooled connections)
  warm    the pool switched on, again (what opening another tab costs once connections are open)
"""

import argparse
import asyncio
import sys
import time
from collections.abc import Awaitable, Callable

from pydantic import BaseModel
from sentinel.adapters.oracle.pool import REGISTRY
from sentinel.api.v1.graph import _picture
from sentinel.config.secrets import init_resolver
from sentinel.config.settings import Settings
from sentinel.graph.activity import load_activity
from sentinel.graph.memory import load_memory
from sentinel.graph.sections import (
    load_parameters,
    load_sessions,
    load_sga_breakdown,
    load_tablespaces,
)
from sentinel.graph.storage import load_storage
from sentinel.graph.wait_activity import load_wait_activity
from sentinel.graph.waits import load_waits

READINGS: tuple[tuple[str, str, Callable[..., Awaitable[BaseModel]]], ...] = (
    ("GraphDB memory", "/graph/memory", load_memory),
    ("GraphDB storage", "/graph/storage", load_storage),
    ("GraphDB activity", "/graph/activity", load_activity),
    ("WaitDB events", "/graph/waits", load_waits),
    ("WaitDB activity", "/wait/activity", load_wait_activity),
    ("MemoryDB SGA", "/memory/sga", load_sga_breakdown),
    ("StorageDB tablespaces", "/storage/tablespaces", load_tablespaces),
    ("ParameterDB", "/parameters", load_parameters),
    ("SessionDB", "/sessions", load_sessions),
)


def _timed(settings: Settings, alias: str, loader: Callable[..., Awaitable[BaseModel]]) -> tuple[float, str]:
    started = time.perf_counter()
    picture = asyncio.run(_picture(settings, alias, loader))
    elapsed = time.perf_counter() - started
    limitations = getattr(picture, "limitations", None) or []
    limitation = getattr(picture, "limitation", None)
    noted = [str(item) for item in limitations if item] + ([str(limitation)] if limitation else [])
    return elapsed, noted[0][:90] if noted else ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--alias", required=True)
    args = parser.parse_args()

    settings = Settings()
    init_resolver(settings.secret_key)
    if settings.synthetic_mode:
        print("FAIL the root .env has SYNTHETIC_MODE=true; the quick check needs a real database")
        return 1
    off = settings.model_copy(update={"oracle_pool_enabled": False})
    on = settings.model_copy(update={"oracle_pool_enabled": True})
    print(f"Timing the tab readings of {args.alias} as {settings.oracle_username} "
          f"(pool max {on.oracle_pool_max}, idle {on.oracle_pool_idle_seconds} s)\n")
    print(f"{'Reading':<24}{'Endpoint':<24}{'before':>9}{'first':>9}{'warm':>9}")

    rows: list[tuple[str, str, float, float, float, str]] = []
    try:
        for name, endpoint, loader in READINGS:
            before, note = _timed(off, args.alias, loader)
            first, _ = _timed(on, args.alias, loader)
            warm, _ = _timed(on, args.alias, loader)
            rows.append((name, endpoint, before, first, warm, note))
            print(f"{name:<24}{endpoint:<24}{before:>8.2f}s{first:>8.2f}s{warm:>8.2f}s")
            if note:
                print(f"{'':<24}note: {note}")
        stats = REGISTRY.stats()
    finally:
        REGISTRY.close_all()

    total_before = sum(row[2] for row in rows)
    total_warm = sum(row[4] for row in rows)
    print(f"\n{'Total':<48}{total_before:>8.2f}s{sum(row[3] for row in rows):>8.2f}s{total_warm:>8.2f}s")
    opened = max((int(str(item["opened"])) for item in stats), default=0)
    print(f"Pooled connections open at the end: {opened} (most allowed {on.oracle_pool_max})")

    failures: list[str] = []
    if opened > on.oracle_pool_max:
        failures.append("the pool opened more connections than ORACLE_POOL_MAX")
    if total_warm >= total_before:
        failures.append("the warm readings were not faster than the readings without the pool")
    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        return 1
    saved = total_before - total_warm
    print(f"PASS warm readings took {total_warm:.2f} s instead of {total_before:.2f} s ({saved:.2f} s less, "
          f"{(saved / total_before * 100) if total_before else 0:.0f}% faster)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
