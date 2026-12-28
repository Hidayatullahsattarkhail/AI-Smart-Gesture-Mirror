"""LLM provider adapters behind one small interface.

``complete(messages, system)`` is blocking; the assistant runs it in a worker
thread. Each provider is optional: a missing SDK or key just disables it.
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Iterator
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

    def complete_with_image(self, prompt: str, system: str, image_jpeg: bytes) -> str:
        """Describe/answer about a camera frame. Providers without vision raise NotImplementedError."""
        raise NotImplementedError

    def stream(self, messages: list[Message], system: str) -> Iterator[str]:
        """Yield the reply in pieces as the model produces them. Default: one piece."""
        yield self.complete(messages, system)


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

    def stream(self, messages: list[Message], system: str) -> Iterator[str]:
        chunks = self.client.chat.completions.create(  # type: ignore[union-attr]
            model=self.model, messages=[{"role": "system", "content": system}, *messages],
            max_tokens=self.cfg.max_tokens, temperature=self.cfg.temperature, stream=True,
        )
        for chunk in chunks:
            if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    def complete_with_image(self, prompt: str, system: str, image_jpeg: bytes) -> str:
        b64 = base64.b64encode(image_jpeg).decode()
        r = self.client.chat.completions.create(  # type: ignore[union-attr]
            model=self.model,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": [
                          {"type": "text", "text": prompt},
                          {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "low"}},
                      ]}],
            max_tokens=self.cfg.max_tokens, temperature=self.cfg.temperature,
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

    def stream(self, messages: list[Message], system: str) -> Iterator[str]:
        from google.genai import types
        contents = [
            types.Content(role="user" if m["role"] == "user" else "model", parts=[types.Part(text=m["content"])])
            for m in messages
        ]
        for chunk in self.client.models.generate_content_stream(  # type: ignore[union-attr]
            model=self.model, contents=contents,
            config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=self.cfg.max_tokens,
                                               temperature=self.cfg.temperature),
        ):
            if getattr(chunk, "text", None):
                yield chunk.text

    def complete_with_image(self, prompt: str, system: str, image_jpeg: bytes) -> str:
        from google.genai import types
        r = self.client.models.generate_content(  # type: ignore[union-attr]
            model=self.model,
            contents=[types.Part.from_bytes(data=image_jpeg, mime_type="image/jpeg"), prompt],
            config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=self.cfg.max_tokens,
                                               temperature=self.cfg.temperature),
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

    def stream(self, messages: list[Message], system: str) -> Iterator[str]:
        with self.client.messages.stream(  # type: ignore[union-attr]
            model=self.model, system=system, messages=messages,
            max_tokens=self.cfg.max_tokens, temperature=self.cfg.temperature,
        ) as s:
            yield from s.text_stream

    def complete_with_image(self, prompt: str, system: str, image_jpeg: bytes) -> str:
        b64 = base64.b64encode(image_jpeg).decode()
        r = self.client.messages.create(  # type: ignore[union-attr]
            model=self.model, system=system, max_tokens=self.cfg.max_tokens, temperature=self.cfg.temperature,
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
                {"type": "text", "text": prompt},
            ]}],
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

    def stream(self, messages: list[Message], system: str) -> Iterator[str]:
        url = self.cfg.api_url.rstrip("/") + "/api/chat"
        payload: dict[str, Any] = {
            "model": self.model, "stream": True,
            "messages": [{"role": "system", "content": system}, *messages],
            "options": {"temperature": self.cfg.temperature, "num_predict": self.cfg.max_tokens},
        }
        try:
            with httpx.stream("POST", url, json=payload, timeout=120) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    piece = (data.get("message") or {}).get("content")
                    if piece:
                        yield piece
                    if data.get("done"):
                        break
        except httpx.HTTPError as e:
            raise RuntimeError(f"Ollama is not reachable at {self.cfg.api_url}: {e}") from e

    def complete_with_image(self, prompt: str, system: str, image_jpeg: bytes) -> str:
        # Needs a vision model such as llava or llama3.2-vision.
        url = self.cfg.api_url.rstrip("/") + "/api/chat"
        payload = {"model": self.model, "stream": False,
                   "messages": [{"role": "system", "content": system},
                                {"role": "user", "content": prompt,
                                 "images": [base64.b64encode(image_jpeg).decode()]}],
                   "options": {"temperature": self.cfg.temperature, "num_predict": self.cfg.max_tokens}}
        r = httpx.post(url, json=payload, timeout=120)
        r.raise_for_status()
        return (r.json().get("message", {}).get("content") or "").strip()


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
