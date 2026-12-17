"""Load ordered OpenAI-compatible LLM provider configuration from TOML."""

from dataclasses import dataclass
import os
from pathlib import Path
import tomllib

from app.core.config import BACKEND_DIR, Settings, get_settings


@dataclass(slots=True)
class ProviderConfig:
    """Single OpenAI-compatible LLM provider entry."""

    name: str
    base_url: str
    api_key_env: str
    model: str
    daily_request_limit: int = 500
    enabled: bool = False


def get_providers_config_path() -> Path:
    """Return path to local providers.toml if present, else providers.example.toml."""
    real_path = BACKEND_DIR / "config" / "providers.toml"
    if real_path.is_file():
        return real_path
    return BACKEND_DIR / "config" / "providers.example.toml"


def load_provider_configs(config_path: Path | None = None) -> list[ProviderConfig]:
    """Load ordered provider list from TOML file."""
    path = config_path or get_providers_config_path()
    if not path.is_file():
        return []

    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    entries = raw.get("providers") or []
    result: list[ProviderConfig] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        base_url = str(item.get("base_url") or "").strip()
        api_key_env = str(item.get("api_key_env") or "").strip()
        if not (name and base_url and api_key_env):
            continue
        result.append(
            ProviderConfig(
                name=name,
                base_url=base_url,
                api_key_env=api_key_env,
                model=str(item.get("model") or "").strip(),
                daily_request_limit=max(0, int(item.get("daily_request_limit", 500))),
                enabled=bool(item.get("enabled", False)),
            )
        )
    return result


def resolve_provider_api_key(
    provider: ProviderConfig,
    settings: Settings | None = None,
) -> str:
    """Look up provider API key from os.environ first, then Settings (.env)."""
    env_val = os.environ.get(provider.api_key_env, "").strip()
    if env_val:
        return env_val
    cfg = settings or get_settings()
    attr_val = getattr(cfg, provider.api_key_env.lower(), "")
    return str(attr_val or "").strip()


def is_provider_ready(
    provider: ProviderConfig,
    settings: Settings | None = None,
) -> bool:
    """Return True if provider is enabled, has a non-empty model ID, and has an API key."""
    return (
        provider.enabled
        and bool(provider.model.strip())
        and bool(resolve_provider_api_key(provider, settings))
    )
