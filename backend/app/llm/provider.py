"""Provider-independent LLM interface (PART 11).

Supported: OpenAI-compatible APIs (incl. self-hosted vLLM/llama.cpp endpoints),
Anthropic-compatible APIs. When no provider is configured, agents fall back to
deterministic rule-based methods and record the method honestly.
"""
from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import httpx

from ..config import get_settings
from ..core.logging import get_logger

log = get_logger(__name__)


class LLMError(RuntimeError):
    pass


class BudgetExceededError(LLMError):
    pass


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    raw: dict = field(default_factory=dict)


# USD per million tokens; conservative defaults, overridable via llm_models table.
DEFAULT_PRICING: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "text-embedding-3-small": (0.02, 0.0),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = DEFAULT_PRICING.get(model, (0.0, 0.0))
    return round(input_tokens / 1e6 * pin + output_tokens / 1e6 * pout, 6)


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def complete(self, messages: list[dict], *, max_tokens: int = 1024,
                 temperature: float = 0.2, json_mode: bool = False) -> LLMResponse: ...


def _retry_request(fn, *, retries: int, timeout: float):
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return fn()
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (429, 500, 502, 503, 504):
                last_exc = exc
            else:
                raise LLMError(f"Provider HTTP {exc.response.status_code}: {exc.response.text[:300]}") from exc
        if attempt < retries:
            time.sleep(min(2 ** attempt, 8))
    raise LLMError(f"Provider unavailable after {retries + 1} attempts: {last_exc}")


class OpenAICompatibleProvider(LLMProvider):
    name = "openai_compatible"

    def __init__(self, base_url: str, api_key: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def complete(self, messages, *, max_tokens=1024, temperature=0.2, json_mode=False) -> LLMResponse:
        settings = get_settings()
        payload: dict = {"model": self.model, "messages": messages,
                         "max_tokens": max_tokens, "temperature": temperature}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        start = time.monotonic()

        def call():
            resp = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload, timeout=settings.llm_timeout_seconds,
            )
            resp.raise_for_status()
            return resp.json()

        data = _retry_request(call, retries=settings.llm_max_retries, timeout=settings.llm_timeout_seconds)
        usage = data.get("usage", {})
        it, ot = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
        return LLMResponse(
            text=data["choices"][0]["message"]["content"],
            provider=self.name, model=self.model,
            input_tokens=it, output_tokens=ot, cost_usd=estimate_cost(self.model, it, ot),
            latency_ms=int((time.monotonic() - start) * 1000), raw=data,
        )

    def embed(self, texts: list[str], model: str) -> list[list[float]]:
        settings = get_settings()

        def call():
            resp = httpx.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": model, "input": texts}, timeout=settings.llm_timeout_seconds,
            )
            resp.raise_for_status()
            return resp.json()

        data = _retry_request(call, retries=settings.llm_max_retries, timeout=settings.llm_timeout_seconds)
        return [item["embedding"] for item in sorted(data["data"], key=lambda x: x["index"])]


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, base_url: str, api_key: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def complete(self, messages, *, max_tokens=1024, temperature=0.2, json_mode=False) -> LLMResponse:
        settings = get_settings()
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        chat = [m for m in messages if m["role"] != "system"]
        if json_mode:
            system += "\nRespond with a single valid JSON object and nothing else."
        payload = {"model": self.model, "max_tokens": max_tokens, "temperature": temperature,
                   "messages": chat}
        if system:
            payload["system"] = system
        start = time.monotonic()

        def call():
            resp = httpx.post(
                f"{self.base_url}/v1/messages",
                headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
                json=payload, timeout=settings.llm_timeout_seconds,
            )
            resp.raise_for_status()
            return resp.json()

        data = _retry_request(call, retries=settings.llm_max_retries, timeout=settings.llm_timeout_seconds)
        usage = data.get("usage", {})
        it, ot = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        text = "".join(block.get("text", "") for block in data.get("content", []))
        return LLMResponse(
            text=text, provider=self.name, model=self.model,
            input_tokens=it, output_tokens=ot, cost_usd=estimate_cost(self.model, it, ot),
            latency_ms=int((time.monotonic() - start) * 1000), raw=data,
        )


def get_provider(purpose: str = "general") -> LLMProvider | None:
    """Return the configured provider for a purpose, or None (rule-based fallback).

    Fallback order: OpenAI-compatible -> Anthropic. Never silently upgrades to a
    more expensive model than configured.
    """
    settings = get_settings()
    if settings.openai_api_key:
        return OpenAICompatibleProvider(settings.openai_base_url, settings.openai_api_key, settings.openai_model)
    if settings.anthropic_api_key:
        return AnthropicProvider(settings.anthropic_base_url, settings.anthropic_api_key, settings.anthropic_model)
    return None


def parse_json_response(text: str) -> dict:
    """Parse and validate structured LLM output; tolerate code fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise LLMError(f"Invalid JSON from model: {exc}") from exc
    if not isinstance(data, dict):
        raise LLMError("Expected JSON object from model")
    return data