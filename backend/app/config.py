"""Application settings, read from environment variables (or a local .env file).

Secrets (the model key, the database password, the session signing key) are only
ever read here, on the server. In Azure they come from Key Vault references.
"""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"

    # Database: SQLite for local development, PostgreSQL in Azure
    database_url: str = "sqlite:///./var/app.db"

    # File storage: a local folder, or Azure Blob Storage when an account URL or a
    # connection string is set
    storage_dir: str = "./var/files"
    azure_storage_account_url: str | None = None
    azure_storage_connection_string: SecretStr | None = None
    azure_storage_container: str = "cv-review"

    # Sessions
    session_secret: SecretStr = SecretStr("dev-only-change-me")
    session_hours: int = 8
    cookie_secure: bool = False
    # Users created at start-up if missing: JSON list of {email, name, role, password}
    bootstrap_users: SecretStr | None = None

    # Whose calendar dates the reports (an IANA name)
    report_timezone: str = "UTC"

    # Background jobs: run the worker inside the API process (local development only)
    run_worker_in_process: bool = False
    worker_poll_seconds: float = 2.0
    job_max_attempts: int = 5

    # The model: OpenAI, or any service with the same Responses API and strict JSON schemas
    # (for Azure OpenAI, https://<resource>.openai.azure.com/openai/v1/)
    llm_base_url: str = "https://api.openai.com/v1/"
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None
    llm_tokens_per_minute: int = 30_000
    llm_reasoning_effort: str | None = "low"  # empty for models that do not reason
    llm_timeout_seconds: float = 180.0
    llm_max_attempts: int = 6
    # What the model sees of a CV: "both" (page images + text layer), "text" or "image"
    extraction_input: str = "both"
    # Upper limits of one answer. An interpretation is long: it describes the whole template,
    # and a reasoning model spends part of the limit before it starts to write.
    extraction_max_output_tokens: int = 6_000
    interpretation_max_output_tokens: int = 16_000


@lru_cache
def get_settings() -> Settings:
    return Settings()
