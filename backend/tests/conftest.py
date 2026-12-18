"""Shared pytest fixtures with isolated SQLite databases and no network access."""

from collections.abc import Generator
import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.queue import AnalysisWorker
from app.api.deps import get_app_settings, get_db, get_worker
from app.core.config import PROJECT_ROOT, Settings
from app.db.session import create_db_engine, reset_engine_cache, run_migrations
from app.main import create_app

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _load_dotenv_stockfish_path() -> None:
    """Populate STOCKFISH_PATH from repo .env if not already set in environment."""
    if "STOCKFISH_PATH" in os.environ:
        return
    env_file = PROJECT_ROOT / ".env"
    if not env_file.is_file():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        if key.strip() == "STOCKFISH_PATH" and val.strip():
            os.environ.setdefault("STOCKFISH_PATH", val.strip().strip("\"'"))
            break


_load_dotenv_stockfish_path()


@pytest.fixture()
def db_url(tmp_path: Path) -> str:
    """Return an isolated temporary SQLite database URL."""
    db_file = tmp_path / "test_chess.db"
    return f"sqlite:///{db_file.as_posix()}"


@pytest.fixture()
def test_settings(db_url: str) -> Settings:
    """Return deterministic test Settings pointing at the temp SQLite DB."""
    return Settings(
        chesscom_username="MorphyFan",
        chesscom_user_agent="blunderproof-test/0.1",
        recent_games_limit=25,
        database_url=db_url,
    )


@pytest.fixture()
def db_session(db_url: str) -> Generator[Session, None, None]:
    """Run Alembic migrations on a temp DB and yield a SQLAlchemy Session."""
    run_migrations(db_url)
    engine = create_db_engine(db_url)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(
    monkeypatch: pytest.MonkeyPatch,
    db_url: str,
    test_settings: Settings,
) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by a freshly migrated temp SQLite database."""
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("CHESSCOM_USERNAME", test_settings.chesscom_username)
    monkeypatch.setenv("CHESSCOM_USER_AGENT", test_settings.chesscom_user_agent)
    reset_engine_cache()
    run_migrations(db_url)

    app = create_app()
    engine = create_db_engine(db_url)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    isolated_worker = AnalysisWorker(session_factory=factory)

    def _override_db() -> Generator[Session, None, None]:
        sess = factory()
        try:
            yield sess
        finally:
            sess.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_app_settings] = lambda: test_settings
    app.dependency_overrides[get_worker] = lambda: isolated_worker

    with TestClient(app) as test_client:
        yield test_client

    isolated_worker.stop()
    app.dependency_overrides.clear()
    engine.dispose()
    reset_engine_cache()
