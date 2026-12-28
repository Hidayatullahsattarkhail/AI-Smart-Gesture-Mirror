"""LLM provider adapters behind one small interface.

``complete(messages, system)`` is blocking; the assistant runs it in a worker
thread. Each provider is optional: a missing SDK or key just disables it.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from mirror.core.config import AIConfig, is_placeholder

log = logging.getLogger(__name__)

Message = dict[str, str]  # {"role": "user" | "assistant", "content": str}

DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "google": "gemini-2.5-flash",
    "anthropic": "claude-haiku-5-5",
    "ollama": "llama3",
}


class LLMProvider:
    name = "none"

    def __init__(self, cfg: AIConfig) -> None:
        self.cfg = cfg
        self.model = cfg.model or DEFAULT_MODELS.get(self.name, "")

    @property
    def available(self) -> bool:
        return False

    def complete(self, messages: list[Message], system: str) -> str:
        raise NotImplementedError


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, cfg: AIConfig) -> None:
        super().__init__(cfg)
        self.client = None
        if is_placeholder(cfg.api_key):
            return
        try:
            from openai import OpenAI
            self.client = OpenAI(api_key=cfg.api_key)
        except ImportError:
            log.warning("openai SDK not installed (pip install openai)")

    @property
    def available(self) -> bool:
        return self.client is not None

    def complete(self, messages: list[Message], system: str) -> str:
        r = self.client.chat.completions.create(  # type: ignore[union-attr]
            model=self.model,
            messages=[{"role": "system", "content": system}, *messages],
            max_tokens=self.cfg.max_tokens,
            temperature=self.cfg.temperature,
        )
        return (r.choices[0].message.content or "").strip()


class GoogleProvider(LLMProvider):
    name = "google"

    def __init__(self, cfg: AIConfig) -> None:
        super().__init__(cfg)
        self.client = None
        if is_placeholder(cfg.api_key):
            return
        try:
            from google import genai
            self.client = genai.Client(api_key=cfg.api_key)
        except ImportError:
            log.warning("google-genai SDK not installed (pip install google-genai)")

    @property
    def available(self) -> bool:
        return self.client is not None

    def complete(self, messages: list[Message], system: str) -> str:
        from google.genai import types
        contents = [
            types.Content(role="user" if m["role"] == "user" else "model", parts=[types.Part(text=m["content"])])
            for m in messages
        ]
        r = self.client.models.generate_content(  # type: ignore[union-attr]
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system, max_output_tokens=self.cfg.max_tokens, temperature=self.cfg.temperature
            ),
        )
        return (r.text or "").strip()


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, cfg: AIConfig) -> None:
        super().__init__(cfg)
        self.client = None
        if is_placeholder(cfg.api_key):
            return
        try:
            from anthropic import Anthropic
            self.client = Anthropic(api_key=cfg.api_key)
        except ImportError:
            log.warning("anthropic SDK not installed (pip install anthropic)")

    @property
    def available(self) -> bool:
        return self.client is not None

    def complete(self, messages: list[Message], system: str) -> str:
        r = self.client.messages.create(  # type: ignore[union-attr]
            model=self.model,
            system=system,
            messages=messages,
            max_tokens=self.cfg.max_tokens,
            temperature=self.cfg.temperature,
        )
        return "".join(block.text for block in r.content if getattr(block, "type", "") == "text").strip()


class OllamaProvider(LLMProvider):
    name = "ollama"

    @property
    def available(self) -> bool:
        return True  # checked per request; a local server may come and go

    def complete(self, messages: list[Message], system: str) -> str:
        url = self.cfg.api_url.rstrip("/") + "/api/chat"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            "stream": False,
            "options": {"temperature": self.cfg.temperature, "num_predict": self.cfg.max_tokens},
        }
        try:
            r = httpx.post(url, json=payload, timeout=60)
            r.raise_for_status()
            return (r.json().get("message", {}).get("content") or "").strip()
        except httpx.HTTPError as e:
            raise RuntimeError(f"Ollama is not reachable at {self.cfg.api_url}: {e}") from e


PROVIDERS: dict[str, type[LLMProvider]] = {
    "openai": OpenAIProvider,
    "google": GoogleProvider,
    "anthropic": AnthropicProvider,
    "ollama": OllamaProvider,
}


def make_provider(cfg: AIConfig) -> LLMProvider | None:
    cls = PROVIDERS.get(cfg.provider)
    if cls is None:
        if cfg.provider != "none":
            log.warning("Unknown AI provider %r", cfg.provider)
        return None
    provider = cls(cfg)
    if provider.available:
        log.info("AI provider: %s (%s)", provider.name, provider.model)
    else:
        log.warning("AI provider %s is not configured (missing key or SDK); assistant uses built-in answers only",
                    provider.name)
    return provider
