"""Typed application settings using pydantic-settings."""

from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings

from sentinel.knowledge.constants import EMBEDDING_DIMENSIONS


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file."""

    # Application
    app_name: str = "Oracle Sentinel AI"
    app_version: str = "0.1.0"
    app_env: str = Field(default="dev", description="dev, test, or production. Model switching is off in production.")
    # Phase 33: the portal's default look. Each user can choose another look for their own browser.
    portal_look: Literal["sentinel_light", "operator_console"] = Field(
        default="sentinel_light", description="Default portal look: sentinel_light or operator_console",
    )
    debug: bool = False
    secret_key: str = Field(default="change-me-in-production", description="Secret key for signing tokens")

    # License: the key text itself, or (when empty) the file holding it. A relative file is read from the repository folder.
    # The same key works for ACBS Sentinel. Without a valid key only sign-in, health and the License page work.
    license_key: str = Field(default="", description="License key text. Overrides LICENSE_FILE and locks the License page's Install")
    license_file: str = Field(default="sentinel.license", description="File holding the license key")

    # PostgreSQL
    database_url: str = Field(
        default="postgresql+psycopg2://postgres:postgres@localhost:5432/sentinel",
        description="PostgreSQL connection string with pgvector",
    )
    database_pool_size: int = 5
    database_max_overflow: int = 10
    # Phase 34: where PostgreSQL runs, and its connection in parts. When app_db_host is set, the parts win over
    # DATABASE_URL. None of these is stored in app_config: that table lives inside the database they point to.
    app_db_loc_postgres: Literal["docker", "local"] = Field(
        default="docker", description="Where the application PostgreSQL runs: docker (docker-compose) or local (installed)",
    )
    app_db_host: str = Field(default="", description="PostgreSQL host. When set, the APP_DB_* parts replace DATABASE_URL")
    app_db_port: int = Field(default=5432, ge=1, le=65535, description="PostgreSQL port")
    app_db_name: str = Field(default="sentinel", description="Application database name")
    app_db_user: str = Field(default="postgres", description="Application database user")
    app_db_password: str = Field(default="", description="Application database password, plain or encrypted with SECRET_KEY")
    app_db_vectors: Literal["auto", "off"] = Field(
        default="auto", description="auto: use pgvector when the database has it; off: keyword-only knowledge search",
    )

    # Oracle
    tns_admin: str | None = Field(
        default=None,
        description="Path to directory containing tnsnames.ora",
    )
    oracle_username: str = Field(default="GSYSTEM", description="Default Oracle monitoring username")
    oracle_password: str | None = Field(
        default=None,
        description="Oracle GSYSTEM password. Can be plain-text or Fernet-encrypted (starts with gAAAAA). "
        "Use `python scripts/encrypt-secret.py` to encrypt. The app decrypts it at startup.",
    )
    oracle_password_secret_ref: str | None = Field(
        default=None,
        description="Secret reference for Oracle password (never the actual password)",
    )
    oracle_connection_timeout: int = Field(default=30, description="Oracle connection timeout in seconds")
    oracle_statement_timeout: int = Field(default=60, description="Oracle statement deadline in seconds")
    # Phase 32: the portal's readings keep a few Oracle connections open per database instead of logging on each time.
    oracle_pool_enabled: bool = Field(
        default=True, description="Keep Oracle connections open for the portal's readings (one small pool per database)",
    )
    oracle_pool_max: int = Field(default=4, ge=1, le=16, description="Most Oracle connections kept open per database")
    oracle_pool_idle_seconds: int = Field(
        default=300, ge=30, le=3600, description="Seconds an unused pooled Oracle connection stays open",
    )

    # Redis
    redis_url: str = Field(default="redis://localhost:6379/0", description="Redis connection string")

    # AI / LLM
    ai_enabled: bool = Field(default=False, description="Enable AI copilot features")
    ai_provider: str = Field(default="disabled", description="AI provider: local, hosted, or disabled")
    ai_local_url: str = Field(default="http://localhost:11434", description="Ollama local URL")
    ai_hosted_api_key_secret_ref: str | None = Field(
        default=None,
        description="Secret reference for hosted LLM API key",
    )
    ai_model_name: str = Field(default="llama3", description="Local model name")
    ai_timeout_seconds: int = Field(default=30, description="LLM request timeout")
    ai_fallback_provider: str = Field(
        default="disabled",
        description="Only disabled is allowed. A local outage must not send data to a hosted model.",
    )
    ai_hosted_vendor: str = Field(
        default="openai",
        description="Hosted API shape: openai or anthropic. Used only when ai_provider is hosted.",
    )
    ai_hosted_api_base: str = Field(
        default="",
        description="Hosted base URL. Empty uses https://api.openai.com/v1 or https://api.anthropic.com.",
    )
    ai_hosted_model: str = Field(default="", description="Hosted model name. Empty uses no hosted model name.")
    ai_max_tool_calls: int = Field(default=5, ge=1, le=8)
    ai_max_output_tokens: int = Field(default=600, ge=64, le=4000)
    ai_max_context_tokens: int = Field(default=12000, ge=500, le=32000)
    ai_require_citations: bool = Field(default=True)
    ai_router_fallback: bool = Field(
        default=True,
        description=(
            "When the fixed router finds no reading, let the model nominate up to three read-only readings "
            "from the allowlist. The server validates each name and fixes the database."
        ),
    )
    ai_supervisor_enabled: bool = Field(
        default=True,
        description=(
            "On a database chat, let the model choose which specialist answers: Oracle knowledge, SQL draft, "
            "this database, company policy, or a change request. The server checks every name it returns. "
            "Off, or with no model, the fixed patterns decide."
        ),
    )
    ai_snapshot_max_age_seconds: int = Field(
        default=900, ge=0, le=86400,
        description=(
            "Answer a database question from an agent snapshot no older than this many seconds, "
            "instead of reading Oracle again. 0 always reads live."
        ),
    )
    ai_fleet_max_databases: int = Field(
        default=25, ge=1, le=200,
        description="Most databases one fleet question reads live. The rest are reported as not read.",
    )
    ai_fleet_concurrency: int = Field(default=4, ge=1, le=16, description="Databases read at the same time for a fleet question")
    ai_fleet_database_timeout_seconds: int = Field(default=45, ge=5, le=180, description="Deadline for one database in a fleet question")
    ai_redact_sensitive_telemetry: bool = Field(default=True)
    # GraphDB and WaitDB history. Stored only while the scheduler runs.
    graph_history_enabled: bool = Field(
        default=True,
        description="Store counter samples so GraphDB and WaitDB open with their charts and meters filled",
    )
    graph_history_interval_seconds: int = Field(
        default=300, ge=60, le=3600, description="Seconds between stored counter samples of one database",
    )
    graph_history_retention_hours: int = Field(
        default=24, ge=1, le=168, description="Hours a stored counter sample is kept before it is deleted",
    )
    # ACBS EOD tab (Phase 31). GSYSTEM reads the ACBS tables; no second account is used.
    acbs_detect_hours: int = Field(
        default=24, ge=1, le=720,
        description="Hours a database's ACBS check is kept before it is read again when the database is opened",
    )
    acbs_error_log_roots: str = Field(
        default="",
        description="Share folders (UNC paths) the LANSA error log x_Err.log may be read from, separated by semicolons",
    )
    acbs_error_log_read_mb: int = Field(default=10, ge=1, le=200, description="MB read from the end of the LANSA error log")
    acbs_error_log_date_order: Literal["dmy", "mdy"] = Field(
        default="dmy", description="Day and month order of error log dates such as 07/10/2026 when no part is over 12",
    )
    # Agents. Each of the first six can be overridden for one database.
    agents_enabled: bool = Field(
        default=False,
        description="Turn the agents on. Off means no snapshot is collected and no investigation runs.",
    )
    agent_snapshot_packs: str = Field(
        default="core,performance",
        description="Snapshot packs collected by default: core, performance, configuration. Comma separated.",
    )
    agent_collect_sensitive: bool = Field(
        default=True,
        description=(
            "Store readings that hold SQL text or session user names. "
            "Stored rows are readable by an admin operator only."
        ),
    )
    agent_snapshot_retention_days: int = Field(
        default=14, ge=1, le=30, description="Days a snapshot is kept before it is deleted",
    )
    agent_snapshot_min_gap_seconds: int = Field(
        default=300, ge=0, le=86400, description="Shortest time between two snapshot collections of one database",
    )
    agent_auto_investigate: bool = Field(
        default=False, description="Investigate a new critical incident automatically, once per incident",
    )
    agent_max_steps: int = Field(default=6, ge=3, le=12, description="Most tool steps in one agent run")
    agent_max_model_calls: int = Field(default=4, ge=0, le=8, description="Most model calls in one agent run")
    agent_run_timeout_seconds: int = Field(default=180, ge=30, le=900, description="Deadline for one agent run")
    agent_sweep_seconds: int = Field(
        default=60, ge=15, le=3600,
        description="How often new critical incidents are checked for an automatic investigation",
    )
    ai_hosted_approved: bool = Field(
        default=False,
        description="Hosted chat stays disabled until this is set with a model, secret reference, and disclosure",
    )
    ai_hosted_privacy_disclosure: str = Field(default="")
    ai_openai_model: str = Field(default="gpt-4o", description="OpenAI model used when the dev admin selects OpenAI")
    ai_openai_api_base: str = Field(default="", description="OpenAI base URL. Empty uses https://api.openai.com/v1.")
    ai_openai_api_key_secret_ref: str = Field(
        default="secret://OPENAI_API_KEY",
        description="Secret reference for the OpenAI key. The value stays in OPENAI_API_KEY.",
    )
    ai_openai_privacy_disclosure: str = Field(
        default="",
        description="Shown when the dev admin selects OpenAI. Empty uses the OpenAI sentence.",
    )
    ai_openai_timeout_seconds: int = Field(default=0, ge=0, le=120, description="OpenAI timeout. 0 uses ai_timeout_seconds.")
    ai_openai_max_output_tokens: int = Field(default=0, ge=0, le=4000, description="OpenAI output limit. 0 uses ai_max_output_tokens.")
    ai_anthropic_model: str = Field(default="", description="Claude model used when the dev admin selects Anthropic.")
    ai_anthropic_api_base: str = Field(default="", description="Anthropic base URL. Empty uses the configured hosted base or https://api.anthropic.com.")
    ai_anthropic_api_key_secret_ref: str = Field(
        default="",
        description="Secret reference for the Anthropic key. The value stays in ANTHROPIC_API_KEY.",
    )
    ai_anthropic_privacy_disclosure: str = Field(
        default="",
        description="Shown when the dev admin selects Claude. Empty uses the configured hosted disclosure.",
    )
    ai_anthropic_timeout_seconds: int = Field(default=0, ge=0, le=120, description="Anthropic timeout. 0 uses ai_timeout_seconds.")
    ai_anthropic_max_output_tokens: int = Field(default=0, ge=0, le=4000, description="Anthropic output limit. 0 uses ai_max_output_tokens.")
    ai_local_model: str = Field(default="", description="Local model used when the dev admin selects local. Empty uses ai_model_name.")
    ai_local_api_key_secret_ref: str = Field(
        default="",
        description="Optional secret reference for the local endpoint. Empty sends no API key.",
    )
    ai_local_privacy_disclosure: str = Field(
        default="",
        description="Shown when the dev admin selects the local model. Empty uses the local-endpoint sentence.",
    )
    ai_local_timeout_seconds: int = Field(default=0, ge=0, le=120, description="Local timeout. 0 uses ai_timeout_seconds.")
    ai_local_max_output_tokens: int = Field(default=0, ge=0, le=4000, description="Local output limit. 0 uses ai_max_output_tokens.")
    # Phase 35: the local model without Ollama. "code" answers in code first; a CPU model (llama.cpp) may refine.
    local_llm: Literal["ollama", "code"] = Field(
        default="ollama", description="ollama: the Ollama server at ai_local_url. code: answers built in code, plus the CPU model when present",
    )
    code_llm_runtime: Literal["llama_cpp", "none"] = Field(
        default="llama_cpp", description="llama_cpp: run llama-server.exe when its verified files are present. none: never start a model program",
    )
    code_llm_dir: str = Field(default="models", description="Folder with llama.cpp/llama-server.exe, the GGUF files and manifest.json")
    code_llm_model_file: str = Field(
        default="qwen2.5-coder-3b-instruct-q4_k_m.gguf", description="Chat model file (GGUF) in code_llm_dir",
    )
    code_llm_embed_file: str = Field(
        default="nomic-embed-text-v1.5.Q8_0.gguf", description="Embedding model file (GGUF). Empty uses word hashing",
    )
    code_llm_port: int = Field(default=8091, ge=1024, le=65000, description="127.0.0.1 port of the CPU model; embeddings use the next port")
    code_llm_threads: int = Field(default=0, ge=0, le=128, description="CPU threads. 0 = cores minus one")
    code_llm_context: int = Field(default=4096, ge=1024, le=32768, description="Context tokens of the CPU model")
    code_llm_answer_seconds: int = Field(default=25, ge=0, le=300, description="Seconds a copilot answer waits for the CPU model. 0 never waits")
    code_llm_agent_seconds: int = Field(default=180, ge=10, le=1800, description="Seconds an agent or a requested slow answer waits")
    code_llm_autostart: bool = Field(default=True, description="Start the CPU model with the API when its files are verified")
    code_llm_supervisor: bool = Field(default=False, description="Let the CPU model route questions (slow); otherwise fixed patterns route")

    # SMTP Notifications
    smtp_enabled: bool = Field(default=False, description="Opt in to SMTP email delivery; portal alerts remain enabled")
    smtp_host: str | None = Field(default=None, description="SMTP server hostname")
    smtp_port: int = Field(default=587, description="SMTP server port")
    smtp_username: str | None = Field(default=None, description="SMTP username")
    smtp_password_secret_ref: str | None = Field(default=None, description="Secret reference for SMTP password")
    smtp_use_tls: bool = Field(default=True, description="Use TLS for SMTP")
    smtp_from_address: str | None = Field(default=None, description="From address for notifications")
    notification_recipients: list[str] = Field(
        default_factory=list, description="Default recipient email addresses for incident notifications",
    )
    notification_max_retries: int = Field(default=3, ge=0, description="Max SMTP send retries per notification")
    notification_retry_backoff_seconds: float = Field(
        default=5.0, ge=0, description="Base exponential backoff delay between SMTP retries",
    )

    # Alert-log rules and incidents
    rules_path: str = Field(default="./rules", description="Path to YAML rule definition files")
    alert_poll_interval_seconds: int = Field(default=120, ge=10, description="Alert-log polling and rule evaluation interval")
    alert_max_lookback_hours: int = Field(default=24, ge=1, description="Maximum alert-log backfill lookback")

    # Scheduler
    scheduler_enabled: bool = Field(default=False, description="Enable APScheduler collection jobs")
    scheduler_default_interval_seconds: int = Field(default=300, description="Default polling interval in seconds")
    scheduler_workers: int = Field(default=4, ge=1, le=32)
    scheduler_reconcile_seconds: int = Field(default=30, ge=1)
    collector_lease_seconds: int = Field(default=1800, ge=60)
    observation_retention_days: int = Field(default=30, ge=1)
    poll_intervals: dict[str, int] = Field(default_factory=lambda: {
        "connectivity": 60, "instance": 300, "storage": 300,
        "fra_archive": 180, "resources": 180, "configuration": 1800,
    })
    stale_after_seconds: dict[str, int] = Field(default_factory=lambda: {
        "connectivity": 180, "instance": 900, "storage": 900,
        "fra_archive": 540, "resources": 540, "configuration": 5400,
    })
    synthetic_mode: bool = Field(default=False, description="Use synthetic adapters; never connect to Oracle")

    @model_validator(mode="after")
    def validate_collection_intervals(self) -> Settings:
        probes = {"connectivity", "instance", "storage", "fra_archive", "resources", "configuration"}
        for name, values in (("poll_intervals", self.poll_intervals),
                             ("stale_after_seconds", self.stale_after_seconds)):
            if set(values) != probes or any(isinstance(v, bool) or v < 1 for v in values.values()):
                raise ValueError(f"{name} must contain a positive interval for each of {sorted(probes)}")
        return self

    # Knowledge ingestion and local embeddings
    knowledge_intake_path: str = Field(
        default="./knowledge-intake",
        description="Path to knowledge intake folders",
    )
    knowledge_enabled: bool = Field(default=False, description="Schedule scans of the knowledge intake folders")
    knowledge_scan_interval_seconds: int = Field(default=300, ge=30, le=86400)
    knowledge_max_file_bytes: int = Field(default=64 * 1024 * 1024, ge=1)
    # Oracle reference manuals run to several thousand pages.
    knowledge_max_pages: int = Field(default=10000, ge=1)
    knowledge_parser_timeout_seconds: float = Field(default=300.0, ge=0.01, le=900)
    knowledge_min_extracted_chars: int = Field(default=20, ge=1)
    knowledge_chunk_size: int = Field(default=800, ge=40)
    knowledge_chunk_overlap: int = Field(default=120, ge=0)
    knowledge_malware_scanner: str = Field(
        default="",
        description="Optional scanner executable. It receives the file path as its only argument; exit code 1 quarantines.",
    )
    embedding_provider: str = Field(
        default="local",
        description="local (word hashing), ollama (an embedding model on this computer), or an approved remote service",
    )
    embedding_model: str = Field(default="local-hashing-v1")
    embedding_ollama_model: str = Field(
        default="nomic-embed-text",
        description="Embedding model served by Ollama. Used when embedding_provider is ollama.",
    )
    embedding_local_url: str = Field(
        default="http://127.0.0.1:11434",
        description="Ollama address for embeddings. It must be on this computer.",
    )
    embedding_batch_size: int = Field(default=32, ge=1, le=256, description="Passages sent to the embedding model at once")
    embedding_timeout_seconds: float = Field(default=120.0, ge=5, le=600)
    embedding_dimensions: int = Field(default=EMBEDDING_DIMENSIONS)
    embedding_remote_url: str = Field(default="")
    embedding_remote_approved: bool = Field(
        default=False,
        description="Remote embeddings stay disabled until this is set with a privacy disclosure",
    )
    embedding_remote_privacy_disclosure: str = Field(default="")

    # Logging
    log_level: str = Field(default="INFO", description="Logging level: DEBUG, INFO, WARNING, ERROR")

    # CORS
    cors_origins: list[str] = Field(
        default=["http://localhost:5173", "http://localhost:3000"],
        description="Allowed CORS origins",
    )

    @model_validator(mode="after")
    def validate_knowledge(self) -> Settings:
        if self.embedding_dimensions != EMBEDDING_DIMENSIONS:
            raise ValueError(
                "embedding_dimensions is fixed at "
                f"{EMBEDDING_DIMENSIONS} until a migration changes the pgvector column",
            )
        if self.embedding_provider not in {"local", "ollama", "remote"}:
            raise ValueError("embedding_provider must be local, ollama, or remote")
        if self.embedding_provider == "ollama":
            from urllib.parse import urlparse

            host = (urlparse(self.embedding_local_url).hostname or "").lower()
            if host not in {"localhost", "127.0.0.1", "::1"}:
                raise ValueError("embedding_local_url must be on this computer when embedding_provider is ollama")
            name = self.embedding_ollama_model.strip()
            if not name or len(name) > 100 or not all(char.isalnum() or char in "._:/-" for char in name):
                raise ValueError("embedding_ollama_model is not a valid model name")
        if self.knowledge_chunk_overlap >= self.knowledge_chunk_size:
            raise ValueError("knowledge_chunk_overlap must be smaller than knowledge_chunk_size")
        if self.embedding_provider == "remote" and (
            not self.embedding_remote_approved
            or not self.embedding_remote_url.strip()
            or not self.embedding_remote_privacy_disclosure.strip()
        ):
            raise ValueError(
                "Remote embeddings require embedding_remote_approved, embedding_remote_url, "
                "and embedding_remote_privacy_disclosure",
            )
        return self

    auth_required: bool = Field(default=False, description="Require an operator sign-in before API use")
    auth_session_hours: int = Field(default=8, ge=1, le=24)
    auth_cookie_secure: bool = Field(default=False, description="Mark the session cookie Secure")
    auth_password_iterations: int = Field(default=200_000, ge=1000, le=1_000_000)
    auth_max_failed_logins: int = Field(default=5, ge=3, le=50, description="Failed sign-ins before a temporary lock")
    auth_lockout_minutes: int = Field(default=15, ge=1, le=1440, description="Length of the sign-in lock and its counting window")
    metrics_public: bool | None = Field(
        default=None,
        description="Serve /metrics without sign-in. Empty means open in dev and test, closed in production.",
    )
    auth_bootstrap_username: str = Field(default="", description="Local account created once when sign-in is enabled")
    auth_bootstrap_password: str = Field(default="")
    auth_bootstrap_role: str = Field(default="admin")
    auth_ad_url: str = Field(default="", description="ldap:// or ldaps:// domain controller")
    auth_ad_domain: str = Field(default="", description="Active Directory DNS name, such as contoso.com")
    auth_ad_base_dn: str = Field(default="", description="Search base; derived from the domain when empty")
    auth_ad_operator_group: str = Field(default="")
    auth_ad_dba_group: str = Field(default="")
    auth_ad_admin_group: str = Field(default="")
    auth_oidc_issuer: str = Field(default="", description="Enterprise IdP issuer, or empty when OIDC is off")
    auth_oidc_client_id: str = Field(default="")
    auth_oidc_client_secret_ref: str = Field(default="", description="secret:// reference; never the client secret")
    auth_oidc_redirect_uri: str = Field(default="http://127.0.0.1:8000/api/v1/auth/oidc/callback")
    auth_oidc_success_url: str = Field(default="http://127.0.0.1:5173/")
    proposal_expiry_hours: int = Field(default=24)
    operations_execution_enabled: bool = Field(
        default=False,
        description="Privileged execution stays off in Release 1. Turning this on also requires operations_execution_approved.",
    )
    operations_execution_approved: bool = Field(
        default=False,
        description="Explicit review acknowledgement. Release 1 still does not execute a statement.",
    )
    operations_require_dual_approval: bool = Field(
        default=True,
        description="Future approval rule. Release 1 does not execute even when this is set.",
    )
    log_json: bool = Field(default=False, description="Emit one JSON object per log line")

    @model_validator(mode="after")
    def validate_ai(self) -> Settings:
        if self.ai_provider not in {"local", "hosted", "disabled"}:
            raise ValueError("ai_provider must be local, hosted, or disabled")
        if self.ai_hosted_vendor not in {"openai", "anthropic"}:
            raise ValueError("ai_hosted_vendor must be openai or anthropic")
        if self.app_env.strip().lower() not in {"dev", "test", "production"}:
            raise ValueError("app_env must be dev, test, or production")
        self.app_env = self.app_env.strip().lower()
        packs = [name.strip().lower() for name in self.agent_snapshot_packs.split(",") if name.strip()]
        if not packs or set(packs) - {"core", "performance", "configuration"}:
            raise ValueError("agent_snapshot_packs must list core, performance, or configuration")
        self.agent_snapshot_packs = ",".join(dict.fromkeys(packs))
        if self.ai_fallback_provider != "disabled":
            raise ValueError("ai_fallback_provider must stay disabled")
        if self.ai_timeout_seconds < 1 or self.ai_timeout_seconds > 120:
            raise ValueError("ai_timeout_seconds must be between 1 and 120")
        for name in (
            "ai_openai_max_output_tokens",
            "ai_anthropic_max_output_tokens",
            "ai_local_max_output_tokens",
        ):
            limit = getattr(self, name)
            if limit != 0 and limit < 64:
                raise ValueError(f"{name} must be 0 or at least 64")
        return self

    @model_validator(mode="after")
    def build_database_url(self) -> Settings:
        """Phase 34: with APP_DB_HOST set, the connection is built from the APP_DB_* parts."""
        if self.app_db_host.strip():
            self.database_url = app_database_url(self)
        return self

    @model_validator(mode="after")
    def validate_auth(self) -> Settings:
        if self.auth_ad_url.strip() and not self.auth_ad_url.lower().startswith(("ldap://", "ldaps://")):
            raise ValueError("auth_ad_url must start with ldap:// or ldaps://")
        if self.auth_bootstrap_role not in {
            "viewer", "operator", "dba", "admin", "auditor", "platform_admin", "security_auditor",
        }:
            raise ValueError("auth_bootstrap_role is not a known role")
        if self.auth_oidc_issuer.strip() and not self.auth_oidc_issuer.lower().startswith("https://"):
            raise ValueError("auth_oidc_issuer must start with https://")
        if self.proposal_expiry_hours < 1 or self.proposal_expiry_hours > 168:
            raise ValueError("proposal_expiry_hours must be between 1 and 168")
        if self.operations_execution_enabled and not self.operations_execution_approved:
            raise ValueError(
                "OPERATIONS_EXECUTION_ENABLED requires OPERATIONS_EXECUTION_APPROVED after a security review",
            )
        if self.auth_required and not self.auth_ad_url.strip() and not self.auth_bootstrap_username.strip():
            raise ValueError("Sign-in requires AUTH_AD_URL or AUTH_BOOTSTRAP_USERNAME")
        if self.auth_required and self.auth_bootstrap_username.strip() and len(self.auth_bootstrap_password) < 8:
            raise ValueError("AUTH_BOOTSTRAP_PASSWORD must be at least 8 characters")
        if self.app_env.strip().lower() == "production":
            if not self.auth_required:
                raise ValueError("APP_ENV=production requires AUTH_REQUIRED=true")
            if self.secret_key == "change-me-in-production" or len(self.secret_key) < 32:
                raise ValueError("APP_ENV=production requires a SECRET_KEY of at least 32 characters that is not the default")
            if not self.auth_cookie_secure:
                raise ValueError("APP_ENV=production requires AUTH_COOKIE_SECURE=true behind TLS")
        return self

    model_config = {
        "env_file": str(Path(__file__).resolve().parents[4] / ".env"),
        "env_file_encoding": "utf-8-sig", "extra": "ignore",  # utf-8-sig: a .env saved with a BOM still loads
    }


def app_database_url(settings: Settings, password: str | None = None) -> str:
    """The SQLAlchemy URL for the APP_DB_* parts. The stored password may be encrypted with SECRET_KEY."""
    from urllib.parse import quote

    from sentinel.config.secrets import SecretResolver

    secret = password if password is not None else (
        SecretResolver(settings.secret_key).resolve(settings.app_db_password) or "" if settings.app_db_password else ""
    )
    user = quote(settings.app_db_user.strip() or "postgres", safe="")
    credentials = f"{user}:{quote(secret, safe='')}" if secret else user
    name = quote(settings.app_db_name.strip() or "sentinel", safe="")
    return f"postgresql+psycopg2://{credentials}@{settings.app_db_host.strip()}:{settings.app_db_port}/{name}"


def get_settings() -> Settings:
    """Get application settings singleton."""
    return Settings()
