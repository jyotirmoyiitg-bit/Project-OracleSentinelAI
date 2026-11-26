"""Settings for ACBS Sentinel, read from ACBSEOD/.env and the environment."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# ACBSEOD/ : relative paths in .env (TNS_ADMIN, the SQLite file) are read from here.
APP_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=APP_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ACBS Sentinel"
    app_version: str = "0.1.0"
    app_env: str = "dev"

    # The app's own store: registered databases and the action log. SQLite by default.
    database_url: str = f"sqlite:///{(APP_ROOT / 'data' / 'acbs_sentinel.db').as_posix()}"

    # Fernet key for encrypted passwords in .env. The same key Oracle Sentinel uses works here.
    secret_key: str = ""

    tns_admin: str = "../tns"

    # Monitoring account: database identity and connection status only.
    oracle_username: str = "GSYSTEM"
    oracle_password: str = ""

    # ACBS account: read-only on BSDTADLS and LX_DTA. Runs the batch statements.
    acbs_username: str = "ACBSUSER"
    acbs_password: str = ""

    oracle_connection_timeout: int = Field(default=30, ge=1, le=300)
    oracle_statement_timeout: int = Field(default=60, ge=1, le=600)

    # The LANSA error log (x_Err.log) on the app server, read over a share. Only files under these folders can be read;
    # separate folders with semicolons, for example \\APPSRV01\ACBSLogs. The path itself is saved per database.
    error_log_roots: str = ""
    # How much of the end of the log is read, in MB.
    error_log_read_mb: int = Field(default=10, ge=1, le=200)
    # Day and month order of dates such as 10/07/2021 when no part is over 12: dmy (10 July) or mdy (7 October).
    error_log_date_order: Literal["dmy", "mdy"] = "dmy"

    # License: the key text itself, or (when empty) the file holding it, relative to ACBSEOD/. The same key as Oracle
    # Sentinel's; point LICENSE_FILE at Oracle Sentinel's file (..\sentinel.license) to share one copy.
    # Without a key that includes ACBS Sentinel, only health and the License page work.
    license_key: str = ""
    license_file: str = "sentinel.license"

    # Demonstration data instead of Oracle, for the browser preview and tests.
    synthetic_mode: bool = False

    cors_origins: list[str] = ["http://localhost:5190", "http://127.0.0.1:5190"]

    def tns_directory(self) -> Path | None:
        if not self.tns_admin.strip():
            return None
        directory = Path(self.tns_admin)
        return directory if directory.is_absolute() else (APP_ROOT / directory).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
