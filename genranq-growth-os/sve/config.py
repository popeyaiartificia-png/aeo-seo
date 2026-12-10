from functools import lru_cache

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# Provider modules use os.environ as well as Settings. Keep .env behavior consistent,
# while explicit deployment variables always take precedence.
load_dotenv(override=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SVE_", env_file=".env", extra="ignore")

    env: str = "dev"  # dev | test | prod
    database_url: str = "postgresql+psycopg://sve:sve@localhost:5432/sve"
    secret_key: str = "dev-insecure-secret-key-change-me"
    base_url: str = "http://localhost:8000"
    cookie_secure: bool = False
    session_ttl_hours: int = 12
    session_idle_minutes: int = 120

    robots_token: str = "ArtificiaBot"
    user_agent: str = "Mozilla/5.0 (compatible; ArtificiaBot/0.1; +https://artificia.ai/bot)"
    crawl_delay_s: float = 1.0
    crawl_max_delay_s: float = 10.0  # cap applied to robots.txt crawl-delay
    crawl_timeout_s: float = 15.0
    crawl_max_bytes: int = 5_000_000
    html_retention_days: int = 30
    job_lease_s: int = 300
    render_enabled: bool = False
    render_max_pages: int = 10
    render_timeout_ms: int = 15000

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@localhost"
    vapid_private_key: str = ""  # PEM (or base64 PEM) P-256 key for browser push; blank = push awaiting setup
    vapid_subject: str = "mailto:ops@localhost"
    tesseract_path: str = ""  # local Tesseract OCR binary; blank = look on PATH
    billing_refunds_enabled: bool = False  # Stripe refund submission stays off unless explicitly enabled

    def validate_for_runtime(self) -> None:
        if self.env == "prod":
            if self.secret_key.startswith("dev-") or len(self.secret_key) < 32:
                raise RuntimeError("SVE_SECRET_KEY must be set to a random value of 32+ chars in prod")
            if not self.cookie_secure:
                raise RuntimeError("SVE_COOKIE_SECURE must be true in prod")


@lru_cache
def get_settings() -> Settings:
    return Settings()
