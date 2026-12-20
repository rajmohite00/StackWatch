"""Application settings loaded from environment variables and validated at startup."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed environment configuration for the API and Celery workers."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Core
    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "StackWatch"
    app_version: str = "0.1.0"
    public_app_url: str = "http://localhost:3000"
    log_level: str = "INFO"

    database_url: str = "sqlite:////data/stackwatch.db"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"

    secret_key: SecretStr = SecretStr(
        "change-me-to-64-random-chars-minimum-for-local-development-only"
    )
    encryption_keys: SecretStr = SecretStr("")
    session_cookie_secure: bool = False

    # Email
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_use_tls: bool = False
    email_from: str = "StackWatch <noreply@stackwatch.example.com>"
    # Render FREE web services block SMTP ports 25/465/587. Free HTTPS alternatives:
    #   resend       - Resend transactional API (RESEND_API_KEY)
    #   gmail_script - your own Gmail via a Google Apps Script relay (GMAIL_SCRIPT_URL)
    #   brevo        - Brevo transactional API (BREVO_API_KEY)
    # "auto" picks resend, then gmail_script, then brevo, then smtp - whichever is configured.
    email_provider: Literal["auto", "resend", "gmail_script", "brevo", "smtp"] = "auto"
    resend_api_key: SecretStr = SecretStr("")
    gmail_script_url: str = ""
    gmail_script_secret: SecretStr = SecretStr("")
    brevo_api_key: SecretStr = SecretStr("")

    # Feature flags
    feature_github: bool = True
    feature_code_suggestions: bool = True

    # GitHub Core App
    github_api_base_url: str = "https://api.github.com"
    github_web_base_url: str = "https://github.com"
    github_app_id: str = ""
    github_app_slug: str = ""
    github_app_client_id: str = ""
    github_app_client_secret: SecretStr = SecretStr("")
    github_app_private_key_path: str = "./Backend/.secrets/github_core.pem"
    github_webhook_secret: SecretStr = SecretStr("")
    github_webhook_secret_previous: SecretStr = SecretStr("")

    # GitHub Code Access App
    github_code_app_id: str = ""
    github_code_app_slug: str = ""
    github_code_app_client_id: str = ""
    github_code_app_client_secret: SecretStr = SecretStr("")
    github_code_app_private_key_path: str = "./Backend/.secrets/github_code.pem"
    github_code_webhook_secret: SecretStr = SecretStr("")
    github_code_webhook_secret_previous: SecretStr = SecretStr("")

    # AI
    llm_provider: str = "fake"
    llm_model: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_base_url: str = ""
    llm_timeout_seconds: int = Field(default=60, ge=5, le=180)
    llm_max_output_tokens: int = Field(default=4000, ge=256, le=16000)
    ai_daily_analysis_limit_per_org: int = Field(default=20, ge=1)
    ai_daily_suggestion_limit_per_org: int = Field(default=10, ge=1)

    # Monitoring & Rate limiting
    check_allow_private_targets: bool = False
    check_user_agent: str = "StackWatch-Monitor/1.0 (+https://stackwatch.example.com/bot)"
    check_worker_region: str = "us-east"
    rate_limit_enabled: bool = True

    # User Flow Monitoring (Playwright)
    flow_runner_mode: Literal["local", "github_actions"] = "local"
    flow_browser_enabled: bool = True
    flow_github_repo: str = ""
    flow_github_workflow: str = "run-flow.yml"
    flow_github_token: SecretStr = SecretStr("")
    flow_runner_callback_secret: SecretStr = SecretStr("")
    limit_flows_per_org: int = 20
    limit_steps_per_flow: int = 25

    @field_validator("flow_runner_mode", mode="before")
    @classmethod
    def normalize_flow_runner_mode(cls, value: object) -> object:
        """Trim accidental whitespace/newlines from Render env vars."""
        if isinstance(value, str):
            return value.strip().lower() or "local"
        return value

    # Default organization limits (PRD §6)
    limit_orgs_per_user: int = 10
    limit_members_per_org: int = 25
    limit_projects_per_org: int = 20
    limit_monitors_per_org: int = 50
    limit_min_check_interval_seconds: int = 60
    limit_notification_channels_per_org: int = 10
    limit_reports_per_org_per_day: int = 20

    # Seed (dev only)
    seed_user_password: SecretStr = SecretStr("change-me-locally")

    # Optional Stripe billing integration
    stripe_secret_key: SecretStr = SecretStr("")
    stripe_webhook_secret: SecretStr = SecretStr("")

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        """Make Supabase/Postgres URLs use the installed psycopg (v3) driver.

        Supabase gives `postgresql://...` (or `postgres://...`). SQLAlchemy maps that to
        psycopg2, which is NOT installed here, so the API would crash on first DB use.
        """
        if not isinstance(value, str):
            return value
        url = value.strip()
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        elif url.startswith("postgresql+psycopg2://"):
            url = "postgresql+psycopg://" + url[len("postgresql+psycopg2://") :]
        return url

    @property
    def ai_enabled(self) -> bool:
        """Return True when an LLM provider is configured."""
        return bool(self.llm_provider.strip())

    @model_validator(mode="after")
    def validate_production_settings(self) -> Settings:
        """Refuse insecure defaults when APP_ENV=production."""
        if self.app_env != "production":
            return self

        errors: list[str] = []
        raw_secret = self.secret_key.get_secret_value()
        if len(raw_secret.encode("utf-8")) < 32 or raw_secret.startswith("change-me"):
            errors.append(
                "SECRET_KEY must be at least 32 bytes and not a placeholder in production."
            )

        if not self.encryption_keys.get_secret_value().strip():
            errors.append("ENCRYPTION_KEYS must be set in production.")

        if self.check_allow_private_targets:
            errors.append("CHECK_ALLOW_PRIVATE_TARGETS must be false in production.")

        if not self.session_cookie_secure:
            errors.append("SESSION_COOKIE_SECURE must be true in production.")

        if self.llm_provider.strip().lower() == "fake":
            errors.append("LLM_PROVIDER=fake is forbidden in production.")

        if self.llm_provider.strip() and not self.llm_api_key.get_secret_value().strip():
            errors.append("LLM_API_KEY must be set when LLM_PROVIDER is enabled in production.")

        if self.feature_github:
            missing_gh = [
                name
                for name, val in (
                    ("GITHUB_APP_ID", self.github_app_id),
                    ("GITHUB_APP_CLIENT_ID", self.github_app_client_id),
                    ("GITHUB_APP_CLIENT_SECRET", self.github_app_client_secret.get_secret_value()),
                    ("GITHUB_WEBHOOK_SECRET", self.github_webhook_secret.get_secret_value()),
                )
                if not val.strip() or val.startswith("change-me")
            ]
            if missing_gh:
                joined = ", ".join(missing_gh)
                errors.append(f"Missing or placeholder GitHub settings in production: {joined}.")

        if errors:
            raise ValueError("Invalid production configuration: " + " ".join(errors))

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings singleton."""
    return Settings()
