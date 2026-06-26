"""Provider-agnostic LLM client for any OpenAI-compatible chat endpoint.

Deliberately stdlib-only (urllib + json) — no SDK, no pip install. The point is
to show the raw request/response contract the harness is built on: messages,
tools, tool_calls, and the token-usage accounting we profile on.

Works against DeepSeek (default), OpenAI, or any OpenAI-compatible server. Set:
    HARNESS_BASE_URL  (default https://api.deepseek.com)
    HARNESS_API_KEY   (required)
    HARNESS_MODEL     (default deepseek-chat)
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any


@dataclass
class LLMResponse:
    """One model turn, plus the numbers the harness profiles on."""
    content: str | None
    tool_calls: list[dict]            # raw OpenAI-style tool_call objects
    prompt_tokens: int
    completion_tokens: int
    latency_s: float
    raw_message: dict = field(default_factory=dict)


class LLMClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        temperature: float = 0.0,
        timeout: float = 120.0,
    ):
        self.base_url = (base_url or os.environ.get("HARNESS_BASE_URL", "https://api.deepseek.com")).rstrip("/")
        self.api_key = api_key or os.environ.get("HARNESS_API_KEY", "")
        self.model = model or os.environ.get("HARNESS_MODEL", "deepseek-chat")
        self.temperature = temperature
        self.timeout = timeout
        if not self.api_key:
            raise RuntimeError("Set HARNESS_API_KEY (see .env.example).")

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            raise RuntimeError(f"LLM HTTP {e.code}: {detail}") from e
        latency = time.monotonic() - t0

        msg = data["choices"][0]["message"]
        usage = data.get("usage", {}) or {}
        return LLMResponse(
            content=msg.get("content"),
            tool_calls=msg.get("tool_calls") or [],
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            latency_s=latency,
            raw_message=msg,
        )
