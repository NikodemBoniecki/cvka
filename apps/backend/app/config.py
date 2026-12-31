"""Application configuration using pydantic-settings."""

import json
import logging
import os
import stat
import tempfile
import threading
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.db_url import normalize_database_url, validate_schema_name
from app.host_guard import LOOPBACK_HOSTS

ALLOWED_LOG_LEVELS = ("CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG")
DEFAULT_LLM_PROVIDER = "openrouter"
DEFAULT_LLM_MODEL = "google/gemini-3.8-flash"
DEFAULT_CHATGPT_MODEL = "gpt-6.1-sol"
logger = logging.getLogger(__name__)
_CONFIG_WRITE_LOCK = threading.Lock()


def get_config_path() -> Path:
    """Return the canonical config path, honoring legacy monkeypatches.

    ``settings.config_path`` owns the runtime location. ``CONFIG_FILE_PATH`` is
    retained as a compatibility alias for existing callers that monkeypatch
    that name; only an explicit change from its import-time value wins over the
    Settings-owned path.
    """
    if CONFIG_FILE_PATH != _IMPORTED_CONFIG_FILE_PATH:
        return CONFIG_FILE_PATH
    return settings.config_path


def normalize_provider(value: Any) -> Any:
    """Strip and lowercase a provider name so ``Anthropic`` matches ``anthropic``.

    Non-strings pass through for the caller's own validation to reject.
    """
    return value.strip().lower() if isinstance(value, str) else value


def _read_config_json() -> dict[str, Any]:
    """Raw read of config.json (no key injection)."""
    config_path = get_config_path()
    if config_path.exists():
        try:
            config = json.loads(config_path.read_text())
        except (json.JSONDecodeError, OSError) as e:
            logger.error("Failed to load config: %s", e)
            return {}
        if isinstance(config, dict) and "provider" in config:
            config["provider"] = normalize_provider(config["provider"])
        return config
    return {}


def _write_config_json(config: dict[str, Any]) -> None:
    """Atomically replace config.json with one complete snapshot.

    Writes are serialized within the process. Callers provide complete
    snapshots, so concurrent in-process updates resolve in lock-acquisition
    order. Cross-process writers still install only complete snapshots because
    replacement is atomic. In both cases the last completed replacement wins;
    this primitive does not merge fields. Directory durability errors after
    replacement are logged: the snapshot is already installed, so callers must
    still acknowledge the save and invalidate cached reads.
    """
    serialized = json.dumps(config, indent=2)
    with _CONFIG_WRITE_LOCK:
        # Follow managed symlinks instead of replacing the link itself. Keep an
        # existing target's access mode; new configurations remain owner-only.
        config_path = get_config_path().resolve()
        config_path.parent.mkdir(parents=True, exist_ok=True)
        existing_mode = (
            stat.S_IMODE(config_path.stat().st_mode) if config_path.exists() else None
        )
        file_descriptor, temporary_name = tempfile.mkstemp(
            dir=config_path.parent,
            prefix=f".{config_path.name}.",
            suffix=".tmp",
        )
        temporary_path = Path(temporary_name)
        try:
            if existing_mode is not None:
                os.chmod(temporary_path, existing_mode)
            with os.fdopen(file_descriptor, "w", encoding="utf-8") as temporary_file:
                file_descriptor = -1
                temporary_file.write(serialized)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_path, config_path)
            if os.name != "nt":
                try:
                    directory_fd = os.open(
                        config_path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                    )
                    try:
                        os.fsync(directory_fd)
                    finally:
                        os.close(directory_fd)
                except OSError:
                    logger.warning(
                        "Config snapshot replaced at %s, but directory durability "
                        "could not be confirmed",
                        config_path,
                        exc_info=True,
                    )
        finally:
            if file_descriptor >= 0:
                os.close(file_descriptor)
            temporary_path.unlink(missing_ok=True)


def save_config_file(config: dict[str, Any]) -> None:
    """Save non-secret configuration and strip retired provider/feature settings."""
    config = dict(config)
    for retired_key in (
        "api_keys",
        "api_key",
        "api_base",
        "api_base_key_binding",
        "content_language",
        "enable_cover_letter",
        "enable_outreach_message",
        "enable_interview_prep",
    ):
        config.pop(retired_key, None)
    _write_config_json(config)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # Keeps DATABASE_URL credentials out of validation errors.
        hide_input_in_errors=True,
    )

    # LLM Configuration
    llm_provider: Literal["openrouter", "chatgpt"] = "openrouter"
    llm_model: str = "gpt-5-nano-2025-08-07"
    openrouter_api_key: str = ""
    log_llm: Literal["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"] = "WARNING"

    @field_validator("llm_provider", mode="before")
    @classmethod
    def set_default_provider(cls, v: Any) -> str:
        """Use OpenRouter for empty or retired providers; normalize the two MVP choices."""
        if not v or (isinstance(v, str) and not v.strip()):
            return "openrouter"
        provider = normalize_provider(v)
        return provider if provider in {"openrouter", "chatgpt"} else "openrouter"

    @field_validator("log_llm", mode="before")
    @classmethod
    def normalize_log_llm_level(cls, v: Any) -> str:
        """Normalize LiteLLM log level from environment values."""
        value = "WARNING" if not v else str(v).strip().upper()
        if value not in ALLOWED_LOG_LEVELS:
            raise ValueError(f"Invalid LOG_LLM: {value}. Allowed: {ALLOWED_LOG_LEVELS}")
        return value

    # Server Configuration
    host: str = "127.0.0.1"
    port: int = 8000
    reload: bool = False
    log_level: Literal["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"] = "INFO"
    # Default on for local debugging; heavy_prompt_traces_enabled blocks hosted setups.
    capture_heavy_prompt_traces: bool = True
    frontend_base_url: str = "http://localhost:3000"
    auth_enabled: bool = False
    # Stripe credentials are optional locally: catalog and quota endpoints still
    # work, while live checkout returns a clear not-configured response.
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_price_plus_monthly: str = ""
    stripe_price_pro_monthly: str = ""
    stripe_price_match_10: str = ""
    stripe_price_match_20: str = ""
    stripe_price_match_50: str = ""
    billing_plus_price_pln: int = 2900
    billing_plus_match_limit: int = 30
    billing_pro_price_pln: int = 5900
    billing_pro_match_limit: int = 100
    # Runtime-only bootstrap secret. Never store it in config.json or logs.
    admin_bootstrap_code: SecretStr = SecretStr("")
    # Comma-separated, server-controlled Google identities with admin access.
    admin_google_emails: str = ""
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    linkedin_oauth_client_id: str = ""
    linkedin_oauth_client_secret: str = ""
    # Remote ChatGPT sign-in uses a user-side SSH loopback tunnel to relay the
    # OAuth callback to this instance. Keep disabled unless the public app is
    # protected by an access gate (for example, Cloudflare Access).
    chatgpt_remote_login_enabled: bool = False
    chatgpt_callback_port: int = Field(default=1455, ge=1024, le=65535)

    # Total timeout for AI operations, including validation, database preloads,
    # model attempts and persistence. Nested stages share one deadline. It MUST be
    # kept in sync with the two frontend layers (Next.js `proxyTimeout` and the
    # client AbortController, both driven by NEXT_PUBLIC_REQUEST_TIMEOUT_MS):
    # whichever layer is shortest aborts first, so raising only one silently fails
    # (this is why issue #776's backend-only workaround didn't work). Local LLMs
    # (Ollama, llama.cpp, …) often need longer than the 240s default; bounded to
    # [30, 1800]s so a stuck request can't hold a worker indefinitely.
    request_timeout_seconds: int = 240
    # Queue work runs in the background and does not hold a browser request open.
    # Heavy resume tailoring can make several sequential model calls, so it gets
    # a separate, longer shared deadline than interactive API requests.
    queue_tailor_timeout_seconds: int = 600
    preview_ttl_seconds: int = Field(default=86400, ge=60, le=604800)

    @field_validator("preview_ttl_seconds", mode="before")
    @classmethod
    def clamp_preview_ttl(cls, value: Any) -> int:
        """Keep invalid preview-lifetime settings from preventing startup."""
        try:
            seconds = int(float(str(value).strip()))
        except (TypeError, ValueError, OverflowError):
            return 86400
        return max(60, min(604800, seconds))

    @field_validator("request_timeout_seconds", mode="before")
    @classmethod
    def clamp_request_timeout(cls, v: Any) -> int:
        """Clamp to [30, 1800] seconds; fall back to 240 on blank/invalid input."""
        if v is None or (isinstance(v, str) and not v.strip()):
            return 240
        try:
            seconds = int(float(str(v).strip()))
        except (TypeError, ValueError, OverflowError):
            # OverflowError guards against inf (int(float("inf"))); ValueError
            # against nan/garbage. A bad env value must never crash startup.
            return 240
        return max(30, min(1800, seconds))

    @field_validator("queue_tailor_timeout_seconds", mode="before")
    @classmethod
    def clamp_queue_tailor_timeout(cls, value: Any) -> int:
        """Clamp queue tailoring to [60, 1800] seconds; default to 600."""
        if value is None or (isinstance(value, str) and not value.strip()):
            return 600
        try:
            seconds = int(float(str(value).strip()))
        except (TypeError, ValueError, OverflowError):
            return 600
        return max(60, min(1800, seconds))

    # Reasoning effort for models that support it (OpenAI gpt-5 family,
    # Anthropic Claude 3.7+, DeepSeek R1, etc.). None means "do not send the
    # param" — the default for maximum compatibility. LiteLLM drops this
    # parameter for providers that don't support it (via drop_params=True).
    reasoning_effort: Literal["minimal", "low", "medium", "high"] | None = None

    @field_validator("reasoning_effort", mode="before")
    @classmethod
    def normalize_reasoning_effort(cls, v: Any) -> Any:
        """Treat empty string (common when env var is blank) as None."""
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, v: Any) -> str:
        """Normalize application log level from environment values."""
        value = "INFO" if not v else str(v).strip().upper()
        if value not in ALLOWED_LOG_LEVELS:
            raise ValueError(
                f"Invalid LOG_LEVEL: {value}. Allowed: {ALLOWED_LOG_LEVELS}"
            )
        return value

    # CORS Configuration
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    @property
    def effective_cors_origins(self) -> list[str]:
        """CORS origins including frontend_base_url for production deployments."""
        origins = list(self.cors_origins)
        url = self.frontend_base_url.strip().rstrip("/")
        if url and url not in origins:
            origins.append(url)
        return origins

    # Set by the Docker image (IN_CONTAINER=1). Inside a container "localhost" is the
    # container itself, so a local model server on the host is not reachable there.
    in_container: bool = False

    # Extra hostnames (comma-separated) the API answers for, besides loopback and
    # the FRONTEND_BASE_URL host; "*" allows any. Set it to reach the app by a LAN
    # address or another name, e.g. ALLOWED_HOSTS=192.168.1.20.
    allowed_hosts: str = ""

    @property
    def effective_allowed_hosts(self) -> list[str]:
        """Hosts the API accepts in ``Host`` / ``X-Forwarded-Host`` (DNS rebinding guard)."""
        hosts = set(LOOPBACK_HOSTS)
        frontend_host = urlsplit(self.frontend_base_url.strip()).hostname
        if frontend_host:
            hosts.add(frontend_host)
        hosts.update(h.strip() for h in self.allowed_hosts.split(",") if h.strip())
        return sorted(hosts)

    # Paths
    data_dir: Path = Path(__file__).parent.parent / "data"
    # Optional separate location for the encrypted ChatGPT plan session. This
    # lets owned tooling isolate its database while sharing the same token file
    # and refresh lock with the main app.
    chatgpt_auth_data_dir: Path | None = None

    # Optional PostgreSQL backend. Unset: SQLite in data_dir.
    database_url: str | None = None
    database_schema: str | None = None

    @field_validator("database_url", mode="before")
    @classmethod
    def parse_database_url(cls, v: Any) -> str | None:
        if v is None or not str(v).strip():
            return None
        return normalize_database_url(str(v))

    @field_validator("database_schema", mode="before")
    @classmethod
    def validate_database_schema(cls, v: Any) -> str | None:
        if v is None or not str(v).strip():
            return None
        return validate_schema_name(str(v).strip())

    @property
    def db_path(self) -> Path:
        """Path to the legacy TinyDB database file (migration source only)."""
        return self.data_dir / "database.json"

    @property
    def sqlite_path(self) -> Path:
        """Path to the SQLite database file (primary data store)."""
        return self.data_dir / "resume_matcher.db"

    @property
    def heavy_prompt_traces_enabled(self) -> bool:
        """Allow sensitive Heavy traces only for an explicitly enabled local SQLite app."""
        frontend_host = urlsplit(self.frontend_base_url.strip()).hostname
        local_hosts = {"localhost", "127.0.0.1", "::1"}
        return (
            self.capture_heavy_prompt_traces
            and self.database_url is None
            and self.host in local_hosts
            and frontend_host in local_hosts
        )

    @property
    def config_path(self) -> Path:
        """Path to config storage file."""
        return self.data_dir / "config.json"

    @property
    def chatgpt_auth_dir(self) -> Path:
        """Directory holding the encrypted ChatGPT session and its lock."""
        return self.chatgpt_auth_data_dir or self.data_dir


settings = Settings()

# Deprecated compatibility alias. Runtime config I/O is owned by
# ``settings.config_path`` through ``get_config_path``; downstream tests and
# integrations that explicitly monkeypatch this name continue to work.
CONFIG_FILE_PATH = settings.config_path
_IMPORTED_CONFIG_FILE_PATH = CONFIG_FILE_PATH
