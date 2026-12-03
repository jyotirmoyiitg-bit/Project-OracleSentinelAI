"""Phase 32: Oracle connections kept open for the portal's readings.

Over a slow link a logon costs several round trips (about 2 seconds at 300 ms each). The portal's readings
take a connection from a small pool per database instead. Only the interactive readings use it: GraphDB,
WaitDB, the database sections, the selected statement, and ACBS EOD. The scheduler, collector, agents,
copilot tools, the registration test, and privileged work keep their own connections.

A connection is handed back rolled back, so no transaction (such as ACBS's read-only one) carries over. Every
acquire tags the session again (module "Oracle Sentinel", action "Portal reading"); a reading may set its own
action after that, as ACBS does. Tags are never set to an empty string: on a live 19c database, an empty
client identifier made the server close the connection (DPY-4011), so they are overwritten, not cleared.
"""

import hashlib
import logging
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import oracledb

from sentinel.config.settings import Settings

logger = logging.getLogger(__name__)

STATEMENT_CACHE = 20
PING_SECONDS = 60
# TCP keepalive (minutes), so a firewall does not cut an idle pooled session.
EXPIRE_MINUTES = 2
# A pool with no open connection for this long is dropped from the registry.
DROP_EMPTY_SECONDS = 1800
MODULE = "Oracle Sentinel"
ACTION = "Portal reading"

PoolKey = tuple[str, str, str, str, int, int]


@dataclass
class _Entry:
    pool: oracledb.ConnectionPool
    alias: str
    empty_since: float | None = None
    owned: set[int] = field(default_factory=set)


def _fingerprint(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()[:16]


def _config_dir(settings: Settings) -> str | None:
    if not settings.tns_admin:
        return None
    from sentinel.adapters.oracle.connection import tns_directory

    return str(tns_directory(settings))


def _password(settings: Settings) -> str:
    from sentinel.adapters.oracle.connection import OracleConnectionManager

    return OracleConnectionManager(settings)._resolve_password(None)


def _reset(connection: oracledb.Connection) -> None:
    """Leave no open transaction for the next reading. Tags are overwritten on the next acquire, never emptied."""
    connection.rollback()


def _tag(connection: oracledb.Connection) -> None:
    connection.module = MODULE
    connection.action = ACTION


class PoolRegistry:
    """One python-oracledb pool per (alias, user, password fingerprint, TNS directory, size, idle time)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pools: dict[PoolKey, _Entry] = {}
        # Which pool each lent connection came from, by id(connection).
        self._lent: dict[int, _Entry] = {}

    def _entry(self, settings: Settings, alias: str) -> _Entry:
        password = _password(settings)
        config_dir = _config_dir(settings)
        key: PoolKey = (
            alias.upper(), settings.oracle_username.upper(), _fingerprint(password), config_dir or "",
            settings.oracle_pool_max, settings.oracle_pool_idle_seconds,
        )
        with self._lock:
            self._drop_empty()
            entry = self._pools.get(key)
            if entry is not None:
                return entry
            pool = oracledb.create_pool(
                user=settings.oracle_username,
                password=password,
                dsn=alias,
                config_dir=config_dir,
                min=0,
                max=settings.oracle_pool_max,
                increment=1,
                timeout=settings.oracle_pool_idle_seconds,
                ping_interval=PING_SECONDS,
                getmode=oracledb.POOL_GETMODE_TIMEDWAIT,
                wait_timeout=settings.oracle_connection_timeout * 1000,
                tcp_connect_timeout=settings.oracle_connection_timeout,
                expire_time=EXPIRE_MINUTES,
                stmtcachesize=STATEMENT_CACHE,
            )
            entry = _Entry(pool=pool, alias=alias)
            self._pools[key] = entry
            logger.info("Oracle pool opened for %s (max %s)", alias, settings.oracle_pool_max)
            return entry

    def _drop_empty(self) -> None:
        """Close pools that have had no open connection for a long time. Called with the lock held."""
        now = time.monotonic()
        for key, entry in list(self._pools.items()):
            opened = _opened(entry.pool)
            if opened or entry.owned:
                entry.empty_since = None
                continue
            if entry.empty_since is None:
                entry.empty_since = now
            elif now - entry.empty_since >= DROP_EMPTY_SECONDS:
                self._close(entry)
                del self._pools[key]

    def acquire(self, settings: Settings, alias: str) -> oracledb.Connection:
        entry = self._entry(settings, alias)
        connection = entry.pool.acquire()
        connection.call_timeout = settings.oracle_statement_timeout * 1000
        _tag(connection)
        with self._lock:
            entry.owned.add(id(connection))
            self._lent[id(connection)] = entry
        return connection

    def release(self, connection: oracledb.Connection) -> None:
        with self._lock:
            entry = self._lent.pop(id(connection), None)
            if entry is not None:
                entry.owned.discard(id(connection))
        try:
            _reset(connection)
        except oracledb.Error:
            # A broken session is dropped from the pool rather than handed to the next reading.
            logger.info("Pooled Oracle connection could not be reset; dropping it")
            if entry is not None:
                try:
                    entry.pool.drop(connection)
                    return
                except oracledb.Error:
                    logger.debug("Dropping the pooled connection failed", exc_info=True)
        if entry is None:
            connection.close()
            return
        try:
            entry.pool.release(connection)
        except oracledb.Error:
            logger.debug("Releasing the pooled connection failed", exc_info=True)

    def close_all(self) -> None:
        with self._lock:
            for entry in self._pools.values():
                self._close(entry)
            self._pools.clear()
            self._lent.clear()

    @staticmethod
    def _close(entry: _Entry) -> None:
        try:
            entry.pool.close(force=True)
            logger.info("Oracle pool closed for %s", entry.alias)
        except Exception:  # shutdown must go on whatever one pool does
            logger.debug("Closing the Oracle pool failed", exc_info=True)

    def stats(self) -> list[dict[str, object]]:
        """Alias, open and busy connections of every pool. No secrets."""
        with self._lock:
            return [
                {"alias": entry.alias, "opened": _opened(entry.pool), "busy": _busy(entry.pool), "max": key[4]}
                for key, entry in self._pools.items()
            ]


def _opened(pool: oracledb.ConnectionPool) -> int:
    try:
        return int(pool.opened)
    except oracledb.Error:
        return 0


def _busy(pool: oracledb.ConnectionPool) -> int:
    try:
        return int(pool.busy)
    except oracledb.Error:
        return 0


REGISTRY = PoolRegistry()


@contextmanager
def pooled_connection(settings: Settings, alias: str) -> Iterator[oracledb.Connection]:
    """A connection from the database's pool, or a new one when ORACLE_POOL_ENABLED is false."""
    if not settings.oracle_pool_enabled:
        connection = _standalone(settings, alias)
        try:
            yield connection
        finally:
            try:
                connection.close()
            except oracledb.Error:
                logger.debug("Closing the Oracle connection failed", exc_info=True)
        return
    connection = REGISTRY.acquire(settings, alias)
    try:
        yield connection
    finally:
        REGISTRY.release(connection)


def _standalone(settings: Settings, alias: str) -> oracledb.Connection:
    """The pre-Phase 32 behaviour: one new logon."""
    connection = oracledb.connect(
        user=settings.oracle_username,
        password=_password(settings),
        dsn=alias,
        config_dir=_config_dir(settings),
        tcp_connect_timeout=settings.oracle_connection_timeout,
    )
    connection.call_timeout = settings.oracle_statement_timeout * 1000
    _tag(connection)
    return connection
