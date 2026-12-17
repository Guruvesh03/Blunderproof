"""Fail-fast OpenAI-compatible LLM client with provider fallback and daily usage limits."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import LlmUsage
from app.llm.config import (
    ProviderConfig,
    is_provider_ready,
    load_provider_configs,
    resolve_provider_api_key,
)

logger = logging.getLogger(__name__)


def utc_day_str() -> str:
    """Return today's UTC date formatted as YYYY-MM-DD."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@dataclass(slots=True)
class LlmCompletion:
    """Successful validated JSON completion from an LLM provider."""

    data: dict[str, Any]
    raw_text: str
    provider: str
    model: str
    tokens_in: int
    tokens_out: int


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _parse_json_object(raw: str) -> dict[str, Any] | None:
    cleaned = _strip_json_fences(raw)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, dict):
        return parsed
    return None


class LlmGateway:
    """Ordered OpenAI-compatible provider chain with fail-fast fallback and usage limits."""

    def __init__(
        self,
        providers: list[ProviderConfig] | None = None,
        *,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout_s: float = 12.0,
    ) -> None:
        self._settings = settings or get_settings()
        self._providers = providers if providers is not None else load_provider_configs()
        self._transport = transport
        self._timeout_s = timeout_s

    @property
    def providers(self) -> list[ProviderConfig]:
        """Return all configured providers (enabled or disabled)."""
        return list(self._providers)

    def active_providers(self) -> list[ProviderConfig]:
        """Return ordered providers that are enabled, have a model ID, and have an API key."""
        return [p for p in self._providers if is_provider_ready(p, self._settings)]

    def has_configured_provider(self) -> bool:
        """Return True if at least one provider is ready to accept requests."""
        return len(self.active_providers()) > 0

    def _get_requests_today(self, db: Session, provider_name: str, day_str: str) -> int:
        row = db.get(LlmUsage, (day_str, provider_name))
        return int(row.requests) if row is not None else 0

    def _record_usage(
        self,
        db: Session,
        provider_name: str,
        day_str: str,
        tokens_in: int,
        tokens_out: int,
    ) -> None:
        row = db.get(LlmUsage, (day_str, provider_name))
        if row is None:
            row = LlmUsage(
                date=day_str,
                provider=provider_name,
                requests=1,
                tokens_in=max(0, tokens_in),
                tokens_out=max(0, tokens_out),
            )
            db.add(row)
        else:
            row.requests += 1
            row.tokens_in += max(0, tokens_in)
            row.tokens_out += max(0, tokens_out)
        db.commit()

    def _call_provider(
        self,
        client: httpx.Client,
        provider: ProviderConfig,
        api_key: str,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
    ) -> tuple[str, int, int] | None:
        url = f"{provider.base_url.rstrip('/')}/chat/completions"
        payload: dict[str, Any] = {
            "model": provider.model,
            "messages": messages,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        try:
            resp = client.post(url, headers=headers, json=payload)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            logger.warning(
                "LLM provider transport failure, failing fast",
                extra={"provider": provider.name, "error_type": type(exc).__name__},
            )
            return None

        if resp.status_code == 429 or resp.status_code >= 400:
            logger.warning(
                "LLM provider HTTP error, failing fast",
                extra={"provider": provider.name, "status_code": resp.status_code},
            )
            return None

        try:
            body = resp.json()
            content = str(body["choices"][0]["message"]["content"])
        except (ValueError, KeyError, IndexError, TypeError):
            logger.warning(
                "LLM provider returned malformed response body",
                extra={"provider": provider.name},
            )
            return None

        usage = body.get("usage") or {}
        tokens_in = int(usage.get("prompt_tokens") or 0)
        tokens_out = int(usage.get("completion_tokens") or 0)
        return content, tokens_in, tokens_out

    def complete_json(
        self,
        db: Session,
        messages: list[dict[str, str]],
        *,
        validate_fn: Callable[[dict[str, Any]], bool] | None = None,
        temperature: float = 0.2,
    ) -> LlmCompletion | None:
        """Call ordered providers with fail-fast fallback and one validation retry on next provider."""
        ready = self.active_providers()
        if not ready:
            return None

        day_str = utc_day_str()
        validation_failures = 0

        with httpx.Client(timeout=self._timeout_s, transport=self._transport) as client:
            for provider in ready:
                if (
                    provider.daily_request_limit > 0
                    and self._get_requests_today(db, provider.name, day_str)
                    >= provider.daily_request_limit
                ):
                    logger.info(
                        "LLM provider daily request limit reached, skipping",
                        extra={"provider": provider.name, "limit": provider.daily_request_limit},
                    )
                    continue

                api_key = resolve_provider_api_key(provider, self._settings)
                if not api_key:
                    continue

                raw_result = self._call_provider(
                    client,
                    provider,
                    api_key,
                    messages,
                    temperature=temperature,
                )
                if raw_result is None:
                    continue

                content, tokens_in, tokens_out = raw_result
                self._record_usage(db, provider.name, day_str, tokens_in, tokens_out)

                parsed = _parse_json_object(content)
                if parsed is None:
                    validation_failures += 1
                    logger.warning(
                        "LLM output was not valid JSON",
                        extra={"provider": provider.name, "attempt": validation_failures},
                    )
                    if validation_failures >= 2:
                        return None
                    continue

                if validate_fn is not None and not validate_fn(parsed):
                    validation_failures += 1
                    logger.warning(
                        "LLM output failed move/schema validation",
                        extra={"provider": provider.name, "attempt": validation_failures},
                    )
                    if validation_failures >= 2:
                        return None
                    continue

                return LlmCompletion(
                    data=parsed,
                    raw_text=content,
                    provider=provider.name,
                    model=provider.model,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                )

        return None
