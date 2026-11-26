"""The app's own store: registered databases and a log of actions. Tables are created at start-up."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import JSON, DateTime, String, Text, create_engine, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class RegisteredDatabase(Base):
    __tablename__ = "acbs_databases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    display_name: Mapped[str] = mapped_column(String(255))
    tns_alias: Mapped[str] = mapped_column(String(255), unique=True)
    environment: Mapped[str] = mapped_column(String(32), default="dev")
    owner: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # What the last connection check found, for each account: connected, failed, or unknown.
    monitor_status: Mapped[str] = mapped_column(String(16), default="unknown")
    monitor_message: Mapped[str] = mapped_column(Text, default="")
    acbs_status: Mapped[str] = mapped_column(String(16), default="unknown")
    acbs_message: Mapped[str] = mapped_column(Text, default="")
    # Read by the monitoring account: which database this alias reaches.
    db_name: Mapped[str] = mapped_column(String(64), default="")
    container: Mapped[str] = mapped_column(String(128), default="")
    instance_name: Mapped[str] = mapped_column(String(64), default="")
    version: Mapped[str] = mapped_column(String(64), default="")
    open_mode: Mapped[str] = mapped_column(String(32), default="")
    # The LANSA error log on the app server, as a UNC path. Empty: not set.
    error_log_path: Mapped[str] = mapped_column(String(1024), default="")


class ActionLog(Base):
    __tablename__ = "acbs_action_log"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    action: Mapped[str] = mapped_column(String(64))
    database_id: Mapped[str] = mapped_column(String(36), default="")
    result: Mapped[str] = mapped_column(String(32))
    detail: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)


class Store:
    def __init__(self, url: str) -> None:
        if url.startswith("sqlite:///"):
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        self.engine: Engine = create_engine(url, connect_args=connect_args)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)
        Base.metadata.create_all(self.engine)
        self._add_missing_columns()

    def _add_missing_columns(self) -> None:
        """Columns added after a store was first made. create_all makes missing tables only."""
        columns = {column["name"] for column in inspect(self.engine).get_columns("acbs_databases")}
        if "error_log_path" not in columns:
            with self.engine.begin() as connection:
                connection.execute(text("ALTER TABLE acbs_databases ADD COLUMN error_log_path VARCHAR(1024) DEFAULT '' NOT NULL"))

    def session(self) -> Iterator[Session]:
        with self._sessions() as session:
            yield session


def record(session: Session, action: str, database_id: str, result: str, detail: dict[str, object] | None = None) -> None:
    session.add(ActionLog(action=action, database_id=database_id, result=result, detail=detail or {}))


def find_by_alias(session: Session, alias: str) -> RegisteredDatabase | None:
    for row in session.scalars(select(RegisteredDatabase)):
        if row.tns_alias.casefold() == alias.casefold():
            return row
    return None
