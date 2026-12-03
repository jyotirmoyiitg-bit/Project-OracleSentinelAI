"""Oracle access for the ACBS EOD tab: one read-only GSYSTEM session per reading, fixed statements, then closed.

The monitoring account and its password are Oracle Sentinel's own (ORACLE_USERNAME, ORACLE_PASSWORD). No second
account is used. Every session runs SET TRANSACTION READ ONLY before it reads anything.
"""

import logging
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

import oracledb

from sentinel.acbs.queries import Statement
from sentinel.adapters.oracle.activity import ACCESS_CODES, oracle_code
from sentinel.config.settings import Settings

logger = logging.getLogger(__name__)

Row = tuple[Any, ...]
# Rows of each statement, in order. None: an optional statement the account may not read.
Results = list[list[Row] | None]
MODULE = "Oracle Sentinel"
ACTION = "ACBS EOD reading"
ROWS_PER_TRIP = 1000
GRANT_HINT = "Run scripts/oracle/05_grant_acbs_gsystem.sql as SYSDBA in this PDB, then choose Check again."


class ReadingError(Exception):
    """A reading could not run. The message is safe to show: it never holds a password."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class Reader(Protocol):
    def read(self, alias: str, statements: Sequence[tuple[Statement, Mapping[str, object]]]) -> Results: ...


def _check(statements: Sequence[tuple[Statement, Mapping[str, object]]]) -> None:
    for statement, binds in statements:
        if set(binds) != set(statement.binds):
            raise ReadingError(f"{statement.name} takes the binds {', '.join(statement.binds) or 'none'}")
        if not all(isinstance(value, str) for value in binds.values()):
            raise ReadingError(f"{statement.name} binds text only")


def oracle_message(exc: oracledb.Error) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
    code = oracle_code(exc)
    if code in ACCESS_CODES:
        return f"{text[:200]}. GSYSTEM cannot read an ACBS table. {GRANT_HINT}"
    return text[:300]


class OracleReader:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def read(self, alias: str, statements: Sequence[tuple[Statement, Mapping[str, object]]]) -> Results:
        _check(statements)
        from sentinel.adapters.oracle.pool import pooled_connection

        # Phase 32: a pooled connection, handed back rolled back and with its tags cleared.
        session = pooled_connection(self.settings, alias)
        try:
            connection = session.__enter__()
        except oracledb.Error as exc:
            logger.warning("ACBS reading could not connect to %s", alias)
            raise ReadingError(oracle_message(exc), oracle_code(exc)) from None
        except Exception:  # noqa: BLE001 -- driver and path errors must not reach the operator
            logger.warning("ACBS reading could not connect to %s", alias)
            raise ReadingError("The database could not be reached") from None
        try:
            connection.module = MODULE
            connection.action = ACTION
            with connection.cursor() as cursor:
                # The session cannot change data, whatever the account was granted.
                cursor.execute("SET TRANSACTION READ ONLY")
            results: Results = []
            for statement, binds in statements:
                results.append(self._run(connection, statement, binds))
            connection.rollback()
            return results
        finally:
            try:
                session.__exit__(None, None, None)
            except oracledb.Error:
                logger.debug("Handing back the ACBS reading session failed", exc_info=True)

    @staticmethod
    def _run(connection: oracledb.Connection, statement: Statement, binds: Mapping[str, object]) -> list[Row] | None:
        with connection.cursor() as cursor:
            # Phase 32: most runs come back with the execute itself (Query03 can return up to 5,000 steps).
            cursor.prefetchrows = ROWS_PER_TRIP
            cursor.arraysize = ROWS_PER_TRIP
            try:
                if statement.char_binds:
                    cursor.setinputsizes(**{name: oracledb.DB_TYPE_CHAR for name in statement.char_binds})
                cursor.execute(statement.sql, dict(binds))
                return [tuple(row) for row in cursor.fetchall()]
            except oracledb.Error as exc:
                code = oracle_code(exc)
                if statement.optional and code in ACCESS_CODES:
                    return None
                raise ReadingError(oracle_message(exc), code) from None


def reader_for(settings: Settings) -> Reader:
    if settings.synthetic_mode:
        from sentinel.acbs.synthetic import SyntheticReader

        return SyntheticReader()
    return OracleReader(settings)
