import hashlib
import hmac
from functools import cached_property
from pathlib import Path
from urllib.parse import quote

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    app_name: str = "AE NetScope"
    app_web_dist_dir: str | None = None
    deployment_platform: str = "local"

    api_cors_origins: str = "http://127.0.0.1:5173"

    database_url_override: str | None = Field(default=None, alias="DATABASE_URL", repr=False)
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str = "ae_netscope"
    postgres_user: str = "ae_netscope"
    postgres_password: str = Field(default="change-me", repr=False)

    redis_host: str = "127.0.0.1"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: str | None = Field(default=None, repr=False)
    redis_rate_limit_fail_open: bool = False

    max_import_json_bytes: int = Field(default=2_000_000, ge=1_024, le=100_000_000)
    max_request_body_bytes: int = Field(default=1_000_000, ge=1_024, le=100_000_000)

    session_secret: str = Field(default="change-me", repr=False)
    data_encryption_key: str | None = Field(default=None, min_length=32, repr=False)
    data_decryption_fallback_keys: str = Field(default="", repr=False)
    mfa_encryption_key: str | None = Field(default=None, repr=False)
    mfa_decryption_fallback_keys: str = Field(default="", repr=False)
    initial_setup_token: str | None = Field(
        default=None,
        min_length=16,
        max_length=1_024,
        repr=False,
    )
    session_cookie_name: str = "ae_netscope_session"
    session_cookie_secure: bool | None = None
    session_cookie_samesite: str = "strict"
    session_ttl_seconds: int = Field(default=28_800, ge=300, le=604_800)
    session_idle_timeout_seconds: int = Field(default=1_800, ge=60, le=86_400)
    session_touch_interval_seconds: int = Field(default=60, ge=10, le=3_600)

    security_headers_enabled: bool = True
    security_hsts_enabled: bool | None = None
    security_hsts_max_age: int = 31536000

    auth_rate_limit_per_minute: int = 5
    auth_failed_login_limit: int = 10
    auth_account_failed_login_limit: int = Field(default=100, ge=1, le=100_000)
    auth_lockout_minutes: int = 15

    auto_update_enabled: bool = False
    auto_update_command: str | None = Field(default=None, repr=False)

    inventory_backup_dir: str | None = None
    inventory_backup_retention_count: int = Field(default=10, ge=1, le=100)
    backup_encryption_key: str | None = Field(default=None, min_length=32, repr=False)
    backup_decryption_fallback_keys: str = Field(default="", repr=False)

    webauthn_rp_id: str | None = None
    webauthn_origin: str | None = None
    webauthn_rp_name: str = "AE NetScope"

    session_record_retention_days: int = Field(default=30, ge=0, le=3_650)
    audit_retention_days: int = Field(default=365, ge=0, le=36_500)

    @field_validator(
        "initial_setup_token",
        "data_encryption_key",
        "mfa_encryption_key",
        "backup_encryption_key",
        "inventory_backup_dir",
        mode="before",
    )
    @classmethod
    def normalize_optional_setup_token(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def effective_inventory_backup_dir(self) -> Path:
        if self.inventory_backup_dir:
            return Path(self.inventory_backup_dir).expanduser()
        if self.app_env == "local":
            return Path(__file__).resolve().parents[2] / "var" / "backups"
        return Path("/app/backups")

    @property
    def effective_backup_encryption_key(self) -> str:
        return (
            self.backup_encryption_key
            or self.data_encryption_key
            or self.mfa_encryption_key
            or self.session_secret
        )

    @property
    def effective_data_encryption_key(self) -> str:
        return self.data_encryption_key or self.mfa_encryption_key or self.session_secret

    @property
    def data_decryption_keys(self) -> list[str]:
        values = [
            self.effective_data_encryption_key,
            *(item.strip() for item in self.data_decryption_fallback_keys.split(",")),
            # Keys the data key used to fall back to, so setting a dedicated key (or only
            # the MFA key) keeps older values readable until startup re-encrypts them.
            self.mfa_encryption_key,
            self.session_secret,
        ]
        return list(dict.fromkeys(item for item in values if item))

    @property
    def backup_decryption_keys(self) -> list[str]:
        values = [
            self.effective_backup_encryption_key,
            *(item.strip() for item in self.backup_decryption_fallback_keys.split(",")),
            # Backups made before a dedicated key was set stay restorable.
            self.data_encryption_key,
            self.mfa_encryption_key,
            self.session_secret,
        ]
        return list(dict.fromkeys(item for item in values if item))

    @cached_property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.api_cors_origins.split(",") if origin.strip()]

    @cached_property
    def database_url(self) -> str:
        if self.database_url_override:
            return self.database_url_override

        if self.app_env == "local":
            database_path = Path(__file__).resolve().parents[2] / "var" / "ae_netscope.local.db"
            database_path.parent.mkdir(exist_ok=True)
            return f"sqlite+aiosqlite:///{database_path.as_posix()}"

        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        ).render_as_string(hide_password=False)

    @cached_property
    def redis_url(self) -> str:
        if self.redis_password:
            password = quote(self.redis_password, safe="")
            return f"redis://default:{password}@{self.redis_host}:{self.redis_port}/{self.redis_db}"
        return f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"

    @cached_property
    def effective_session_cookie_secure(self) -> bool:
        if self.session_cookie_secure is not None:
            return self.session_cookie_secure
        return self.app_env == "production"

    @property
    def effective_initial_setup_token(self) -> str | None:
        if self.initial_setup_token:
            return self.initial_setup_token.strip()

        session_secret = self.session_secret.strip()
        unsafe_placeholder = session_secret == "change-me" or session_secret.startswith(
            "change-me-"
        )
        if self.app_env != "local" and len(session_secret) >= 32 and not unsafe_placeholder:
            # Derived, never the secret itself: the token is typed into a browser, often
            # over plain HTTP, and the session secret also signs sessions and backs the
            # encryption keys. The startup log prints it while setup is pending.
            digest = hmac.new(
                session_secret.encode("utf-8"),
                b"AE NetScope initial setup token v1",
                hashlib.sha256,
            ).hexdigest()
            return f"setup-{digest[:32]}"
        return None

    @property
    def initial_setup_token_is_derived(self) -> bool:
        return not self.initial_setup_token and self.effective_initial_setup_token is not None

    @property
    def encryption_keys_derived_from_session_secret(self) -> list[str]:
        """Name the encryption keys that fall back to SESSION_SECRET."""
        derived = []
        if not self.data_encryption_key and not self.mfa_encryption_key:
            derived.append("DATA_ENCRYPTION_KEY")
        if not self.mfa_encryption_key:
            derived.append("MFA_ENCRYPTION_KEY")
        if (
            not self.backup_encryption_key
            and not self.data_encryption_key
            and not self.mfa_encryption_key
        ):
            derived.append("BACKUP_ENCRYPTION_KEY")
        return derived

    @cached_property
    def effective_hsts_enabled(self) -> bool:
        if self.security_hsts_enabled is not None:
            return self.security_hsts_enabled
        return self.app_env == "production"

    def runtime_security_errors(self) -> list[str]:
        if self.app_env in {"local", "test"}:
            return []

        errors: list[str] = []
        if _is_unsafe_secret(self.session_secret, minimum_length=32):
            errors.append(
                "SESSION_SECRET must be a non-placeholder secret of at least 32 characters."
            )
        if not self.database_url_override and _is_missing_or_placeholder(
            self.postgres_password
        ):
            errors.append("POSTGRES_PASSWORD must not use a public placeholder value.")
        if _is_missing_or_placeholder(self.redis_password):
            errors.append("REDIS_PASSWORD must be configured with a non-placeholder value.")
        if self.redis_rate_limit_fail_open:
            errors.append("REDIS_RATE_LIMIT_FAIL_OPEN must be false outside local development.")
        return errors


def _is_unsafe_secret(value: str | None, *, minimum_length: int = 16) -> bool:
    normalized = (value or "").strip().lower()
    return (
        len(normalized) < minimum_length
        or normalized.startswith("change-me")
        or normalized.startswith("replace-with")
        or normalized.startswith("changeme")
    )


def _is_missing_or_placeholder(value: str | None) -> bool:
    normalized = (value or "").strip().lower()
    return not normalized or normalized.startswith(
        ("change-me", "replace-with", "changeme")
    )


settings = Settings()
