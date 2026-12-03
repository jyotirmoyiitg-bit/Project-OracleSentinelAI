"""Phase 32: pooled Oracle connections for the portal's readings, and readings run at the same time."""

import asyncio
import time
from contextlib import asynccontextmanager

import oracledb
import pytest

from sentinel.adapters.oracle import activity, pool
from sentinel.adapters.oracle.activity import ActivityUnavailable, collect_rows, pooled_reader
from sentinel.config.settings import Settings
from sentinel.graph import memory


class FakeConnection:
    def __init__(self) -> None:
        self.call_timeout = 0
        self.module = "x"
        self.action = "y"
        self.client_identifier = "z"
        self.rolled_back = 0
        self.closed = False

    def rollback(self) -> None:
        self.rolled_back += 1

    def close(self) -> None:
        self.closed = True


class FakePool:
    def __init__(self, **kwargs: object) -> None:
        self.kwargs = kwargs
        self.lent: list[FakeConnection] = []
        self.released: list[FakeConnection] = []
        self.closed = False

    @property
    def opened(self) -> int:
        return len(self.lent)

    @property
    def busy(self) -> int:
        return len(self.lent) - len(self.released)

    def acquire(self) -> FakeConnection:
        connection = FakeConnection()
        self.lent.append(connection)
        return connection

    def release(self, connection: FakeConnection) -> None:
        self.released.append(connection)

    def drop(self, connection: FakeConnection) -> None:
        self.released.append(connection)

    def close(self, force: bool = False) -> None:
        self.closed = True


@pytest.fixture
def pools(monkeypatch: pytest.MonkeyPatch) -> list[FakePool]:
    created: list[FakePool] = []

    def create_pool(**kwargs: object) -> FakePool:
        created.append(FakePool(**kwargs))
        return created[-1]

    monkeypatch.setattr(pool.oracledb, "create_pool", create_pool)
    monkeypatch.setattr(pool, "_password", lambda settings: settings.oracle_password or "secret")
    monkeypatch.setattr(pool, "REGISTRY", pool.PoolRegistry())
    return created


def _settings(**update: object) -> Settings:
    base = Settings(synthetic_mode=False, oracle_password="secret", tns_admin=None)
    return base.model_copy(update={"oracle_pool_enabled": True, **update})


def test_one_pool_per_database_reused_across_readings(pools: list[FakePool]) -> None:
    settings = _settings()
    for _ in range(3):
        with pool.pooled_connection(settings, "MY19C"):
            pass
    assert len(pools) == 1
    created = pools[0].kwargs
    assert created["dsn"] == "MY19C" and created["user"] == settings.oracle_username
    assert created["min"] == 0 and created["max"] == 4 and created["timeout"] == 300
    assert created["ping_interval"] == pool.PING_SECONDS and created["stmtcachesize"] == pool.STATEMENT_CACHE
    assert created["getmode"] == oracledb.POOL_GETMODE_TIMEDWAIT
    assert "secret" not in repr(pool.REGISTRY.stats())


def test_another_database_or_a_changed_password_gets_its_own_pool(pools: list[FakePool]) -> None:
    with pool.pooled_connection(_settings(), "MY19C"):
        pass
    with pool.pooled_connection(_settings(), "PDBORCL"):
        pass
    with pool.pooled_connection(_settings(oracle_password="rotated"), "MY19C"):
        pass
    assert len(pools) == 3


def test_a_connection_is_handed_back_rolled_back_and_tagged_again_on_acquire(pools: list[FakePool]) -> None:
    settings = _settings(oracle_statement_timeout=45)
    with pool.pooled_connection(settings, "MY19C") as connection:
        assert connection.call_timeout == 45_000
        assert (connection.module, connection.action) == (pool.MODULE, pool.ACTION)
        connection.action = "ACBS EOD reading"
    assert connection.rolled_back == 1
    assert pools[0].released == [connection]
    # Never emptied: an empty client identifier made a live 19c server close the connection (DPY-4011).
    assert connection.client_identifier == "z"


def test_switching_the_pool_off_logs_on_each_time(pools: list[FakePool], monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[FakeConnection] = []

    def connect(**_kwargs: object) -> FakeConnection:
        opened.append(FakeConnection())
        return opened[-1]

    monkeypatch.setattr(pool.oracledb, "connect", connect)
    with pool.pooled_connection(_settings(oracle_pool_enabled=False), "MY19C"):
        pass
    assert pools == [] and len(opened) == 1 and opened[0].closed


def test_close_all_closes_every_pool(pools: list[FakePool]) -> None:
    for alias in ("MY19C", "PDBORCL"):
        with pool.pooled_connection(_settings(), alias):
            pass
    pool.REGISTRY.close_all()
    assert all(item.closed for item in pools)
    assert pool.REGISTRY.stats() == []


def test_a_database_that_is_down_is_tried_once(monkeypatch: pytest.MonkeyPatch) -> None:
    tries: list[str] = []

    def create_pool(**kwargs: object) -> FakePool:
        fake = FakePool(**kwargs)

        def refuse() -> FakeConnection:
            tries.append("logon")
            raise oracledb.DatabaseError("ORA-12170: TNS:Connect timeout occurred")

        fake.acquire = refuse  # type: ignore[method-assign]
        return fake

    monkeypatch.setattr(pool.oracledb, "create_pool", create_pool)
    monkeypatch.setattr(pool, "_password", lambda _settings: "secret")
    monkeypatch.setattr(pool, "REGISTRY", pool.PoolRegistry())

    async def run() -> list[object]:
        async with pooled_reader(_settings(), "MY19C") as reader:
            return await asyncio.gather(
                *(reader(_settings(), "MY19C", kind) for kind in ("memory", "sessions", "top_sql")),
                return_exceptions=True,
            )

    results = asyncio.run(run())
    assert all(isinstance(item, ActivityUnavailable) for item in results)
    assert tries == ["logon"]


def test_the_scheduler_paths_do_not_use_the_pool(pools: list[FakePool], monkeypatch: pytest.MonkeyPatch) -> None:
    """shared_reader (history sampler, MCP) and read_rows keep logging on themselves."""
    logons: list[str] = []

    class Manager:
        def __init__(self, _settings: Settings) -> None:
            pass

        async def connect(self, alias: str, username: str | None = None, password: str | None = None) -> FakeConnection:
            logons.append(alias)
            raise oracledb.DatabaseError("stop")

        async def close_connection(self, _connection: object) -> None:
            pass

    monkeypatch.setattr("sentinel.adapters.oracle.connection.OracleConnectionManager", Manager)

    async def run() -> None:
        async with activity.shared_reader(_settings(), "MY19C") as reader:
            with pytest.raises(ActivityUnavailable):
                await reader(_settings(), "MY19C", "memory")

    asyncio.run(run())
    assert logons == ["MY19C"] and pools == []


def test_readings_of_one_tab_run_at_the_same_time() -> None:
    asked: list[str] = []

    async def slow(_settings: Settings, _alias: str, kind: str) -> tuple[list[dict[str, str]], str]:
        asked.append(kind)
        await asyncio.sleep(0.2)
        return [], ""

    started = time.perf_counter()
    together = asyncio.run(memory.load_memory(_settings(), "MY19C", slow))
    elapsed = time.perf_counter() - started
    assert len(asked) == 7
    assert elapsed < 0.6, f"7 readings of 0.2 s took {elapsed:.2f} s"

    async def quick(settings: Settings, alias: str, kind: str) -> tuple[list[dict[str, str]], str]:
        return [], ""

    assert together.model_dump(exclude={"collected_at"}) == asyncio.run(
        memory.load_memory(_settings(), "MY19C", quick),
    ).model_dump(exclude={"collected_at"})


def test_one_failed_reading_does_not_clear_the_others() -> None:
    synthetic = Settings(synthetic_mode=True)
    expected = asyncio.run(memory.load_memory(synthetic, "SYNTHETIC_PDB"))

    async def partly(settings: Settings, alias: str, kind: str) -> tuple[list[dict[str, str]], str]:
        if kind == "get_pga_status":
            raise ActivityUnavailable(12170)
        return await memory._synthetic_reader(settings, alias, kind)

    picture = asyncio.run(memory.load_memory(synthetic, "SYNTHETIC_PDB", partly))
    assert picture.sga.model_dump() == expected.sga.model_dump()
    assert picture.pga.limitation


def test_rows_come_back_with_the_execute() -> None:
    order: list[str] = []

    class Cursor:
        description = (("NAME",),)

        def __setattr__(self, name: str, value: object) -> None:
            if name in ("prefetchrows", "arraysize"):
                order.append(f"{name}={value}")
            object.__setattr__(self, name, value)

        def execute(self, _sql: str) -> None:
            order.append("execute")

        def fetchall(self) -> list[tuple[str]]:
            return [("x",)]

        def close(self) -> None:
            pass

    class Connection:
        def cursor(self) -> Cursor:
            return Cursor()

    collect_rows(Connection(), "memory")  # type: ignore[arg-type]
    assert order[:3] == [f"prefetchrows={activity.ROWS_PER_TRIP}", f"arraysize={activity.ROWS_PER_TRIP}", "execute"]


def test_graph_endpoints_use_the_pooled_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    from sentinel.api.v1 import graph as graph_api

    used: list[str] = []

    @asynccontextmanager
    async def fake(_settings: Settings, alias: str):  # type: ignore[no-untyped-def]
        used.append(alias)

        async def reader(_s: Settings, _a: str, _kind: str) -> tuple[list[dict[str, str]], str]:
            return [], ""

        yield reader

    monkeypatch.setattr(graph_api, "pooled_reader", fake)
    asyncio.run(graph_api._picture(_settings(), "MY19C", memory.load_memory))
    assert used == ["MY19C"]
