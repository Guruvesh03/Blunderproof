"""Query GET {base_url}/models on each configured provider and print available model IDs."""

import sys
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.llm.config import load_provider_configs, resolve_provider_api_key


def list_provider_models() -> int:
    """Print model IDs returned by each provider with an available API key."""
    settings = get_settings()
    providers = load_provider_configs()
    if not providers:
        print(
            "No providers configured in backend/config/providers.toml or providers.example.toml."
        )
        return 1

    any_checked = False
    for provider in providers:
        api_key = resolve_provider_api_key(provider, settings)
        if not api_key:
            print(f"[{provider.name}] skipped ({provider.api_key_env} not set)")
            continue

        any_checked = True
        url = f"{provider.base_url.rstrip('/')}/models"
        print(f"[{provider.name}] GET {url}")
        try:
            resp = httpx.get(
                url,
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=10.0,
            )
            if resp.status_code != 200:
                print(f"  HTTP {resp.status_code}: {resp.text[:200]}")
                continue
            payload = resp.json()
            models = payload.get("data") or payload.get("models") or []
            ids = [
                str(m.get("id") or m.get("name") or "")
                for m in models
                if isinstance(m, dict)
            ]
            ids = [mid for mid in ids if mid]
            for mid in ids:
                print(f"  - {mid}")
            if not ids:
                print("  (no models returned)")
        except httpx.HTTPError as exc:
            print(f"  Request failed: {exc}")

    if not any_checked:
        print("No provider API keys found in environment or .env.")
    return 0


if __name__ == "__main__":
    raise SystemExit(list_provider_models())
