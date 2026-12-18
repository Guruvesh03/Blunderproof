"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache
import json
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = Path(__file__).resolve().parents[3]


def resolve_database_url(database_url: str, root: Path = PROJECT_ROOT) -> str:
    """Resolve relative SQLite URLs and normalize Postgres URLs for psycopg v3."""
    raw = database_url.strip()
    if raw.startswith("postgres://"):
        return "postgresql+psycopg://" + raw[len("postgres://") :]
    if raw.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw[len("postgresql://") :]

    prefix = "sqlite:///"
    if (
        raw.startswith(prefix)
        and not raw.startswith("sqlite:////")
        and raw != "sqlite:///:memory:"
    ):
        raw_path = raw[len(prefix) :]
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            abs_path = (root / candidate).resolve()
            return f"sqlite:///{abs_path.as_posix()}"
    return raw


def ensure_sqlite_parent_dir(database_url: str) -> None:
    """Ensure the parent directory for a file-backed SQLite database exists."""
    prefix = "sqlite:///"
    if database_url.startswith(prefix) and database_url != "sqlite:///:memory:":
        db_path_str = database_url[len(prefix) :]
        if db_path_str.startswith("/") and len(db_path_str) > 2 and db_path_str[2] == ":":
            db_path_str = db_path_str[1:]
        Path(db_path_str).parent.mkdir(parents=True, exist_ok=True)


def parse_origins_value(raw: str | list[str]) -> list[str]:
    """Parse ALLOWED_ORIGINS from comma-separated text or JSON list."""
    if isinstance(raw, list):
        return [item.strip() for item in raw if item and item.strip()]
    text = raw.strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except json.JSONDecodeError:
            pass
    return [part.strip() for part in text.split(",") if part.strip()]


class Settings(BaseSettings):
    """Typed runtime settings loaded from .env and environment variables."""

    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    chesscom_username: str = ""
    chesscom_user_agent: str = "blunderproof (contact: your-email@example.com)"
    engine_mode: str = "native"
    stockfish_path: str = ""
    engine_depth: int = 14
    engine_threads: int = 2
    engine_hash_mb: int = 128
    recent_games_limit: int = 25

    groq_api_key: str = ""
    cerebras_api_key: str = ""
    gemini_api_key: str = ""
    openrouter_api_key: str = ""
    ask_daily_limit: int = 25

    app_token: str = ""
    allowed_origins: str = ""
    rate_limit_per_minute: int = 120

    database_url: str = "sqlite:///data/chess.db"
    cors_origins: list[str] = ["http://localhost:5173"]
    log_level: str = "INFO"

    @property
    def resolved_database_url(self) -> str:
        """Return database URL normalized for SQLite paths or psycopg Postgres."""
        return resolve_database_url(self.database_url)

    @property
    def resolved_engine_mode(self) -> Literal["native", "browser"]:
        """Return validated engine execution mode ('native' or 'browser')."""
        mode = self.engine_mode.strip().lower() or "native"
        if mode not in ("native", "browser"):
            raise ValueError(f"Unsupported ENGINE_MODE '{self.engine_mode}'. Use 'native' or 'browser'.")
        return mode  # type: ignore[return-value]

    @property
    def resolved_cors_origins(self) -> list[str]:
        """Return configured CORS origins from ALLOWED_ORIGINS with local fallback."""
        parsed = parse_origins_value(self.allowed_origins)
        return parsed if parsed else list(self.cors_origins)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
