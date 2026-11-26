"""Oracle access through tnsnames.ora aliases, with the two accounts from .env.

Each reading opens one session, makes it read-only, runs fixed statements, and closes it.
"""

import logging
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

import oracledb

from acbs_sentinel.queries import Account, Statement
from acbs_sentinel.secrets import PasswordError, resolve_password
from acbs_sentinel.settings import Settings

logger = logging.getLogger(__name__)

Row = tuple[Any, ...]


class ReadingError(Exception):
    """A reading could not run. The message is safe to show: it never holds a password."""


class Gateway(Protocol):
    def aliases(self) -> list[str]: ...

    def read(self, alias: str, account: Account, statements: Sequence[tuple[Statement, Mapping[str, object]]]) -> list[list[Row]]: ...


def oracle_message(exc: oracledb.Error) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
    return text[:300]


class OracleGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def aliases(self) -> list[str]:
        directory = self.settings.tns_directory()
        if directory is None or not (directory / "tnsnames.ora").is_file():
            raise ReadingError("TNS_ADMIN in ACBSEOD/.env must point to a folder with a readable tnsnames.ora")
        return sorted(oracledb.ConnectParams(config_dir=str(directory)).get_network_service_names())

    def _credentials(self, account: Account) -> tuple[str, str]:
        if account == "monitor":
            user, value, name = self.settings.oracle_username, self.settings.oracle_password, "ORACLE_PASSWORD"
        else:
            user, value, name = self.settings.acbs_username, self.settings.acbs_password, "ACBS_PASSWORD"
        if not user.strip():
            raise ReadingError(f"{'ORACLE_USERNAME' if account == 'monitor' else 'ACBS_USERNAME'} is not set in ACBSEOD/.env")
        if not value:
            raise ReadingError(f"{name} is not set in ACBSEOD/.env")
        try:
            return user.strip(), resolve_password(value, self.settings.secret_key, name)
        except PasswordError as exc:
            raise ReadingError(str(exc)) from exc

    def read(self, alias: str, account: Account, statements: Sequence[tuple[Statement, Mapping[str, object]]]) -> list[list[Row]]:
        for statement, binds in statements:
            if statement.account != account:
                raise ReadingError(f"{statement.name} runs as the {statement.account} account")
            if set(binds) != set(statement.binds):
                raise ReadingError(f"{statement.name} takes the binds {', '.join(statement.binds) or 'none'}")
        user, password = self._credentials(account)
        directory = self.settings.tns_directory()
        try:
            connection = oracledb.connect(
                user=user,
                password=password,
                dsn=alias,
                config_dir=str(directory) if directory else None,
                tcp_connect_timeout=self.settings.oracle_connection_timeout,
            )
        except oracledb.Error as exc:
            logger.warning("Could not connect to %s as the %s account", alias, account)
            raise ReadingError(oracle_message(exc)) from exc
        try:
            connection.call_timeout = self.settings.oracle_statement_timeout * 1000
            connection.module = "ACBS Sentinel"
            connection.action = "read-only reading"
            results: list[list[Row]] = []
            with connection.cursor() as cursor:
                # The session cannot change data, whatever the account was granted.
                cursor.execute("SET TRANSACTION READ ONLY")
            for statement, binds in statements:
                with connection.cursor() as cursor:
                    if statement.char_binds:
                        cursor.setinputsizes(**{name: oracledb.DB_TYPE_CHAR for name in statement.char_binds})
                    cursor.execute(statement.sql, dict(binds))
                    results.append([tuple(row) for row in cursor.fetchall()])
            connection.rollback()
            return results
        except oracledb.Error as exc:
            raise ReadingError(oracle_message(exc)) from exc
        finally:
            try:
                connection.close()
            except oracledb.Error:
                logger.debug("Closing the Oracle session failed", exc_info=True)
