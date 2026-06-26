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
        max_retries: int = 5,
        backoff_base: float = 1.0,
    ):
        self.base_url = (base_url or os.environ.get("HARNESS_BASE_URL", "https://api.deepseek.com")).rstrip("/")
        self.api_key = api_key or os.environ.get("HARNESS_API_KEY", "")
        self.model = model or os.environ.get("HARNESS_MODEL", "deepseek-chat")
        self.temperature = temperature
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base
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
        payload = json.dumps(body).encode("utf-8")

        # Retry transient failures (429, 5xx, timeouts, connection resets) with
        # exponential backoff. A real harness must survive a flaky network without
        # crashing the whole eval — and without hammering a rate-limited endpoint.
        # 402 (payment required / out of balance) is NOT transient: fail fast.
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            req = urllib.request.Request(
                f"{self.base_url}/chat/completions",
                data=payload,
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
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")
                if e.code == 402:
                    raise RuntimeError(f"LLM HTTP 402 (out of balance): {detail}") from e
                if e.code != 429 and e.code < 500:
                    # 4xx other than rate-limit are our bug (bad request) — don't retry.
                    raise RuntimeError(f"LLM HTTP {e.code}: {detail}") from e
                last_err = RuntimeError(f"LLM HTTP {e.code}: {detail}")
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                last_err = RuntimeError(f"LLM network error: {e}")
            except (KeyError, json.JSONDecodeError) as e:
                last_err = RuntimeError(f"LLM malformed response: {e}")

            if attempt < self.max_retries - 1:
                # 1s, 2s, 4s, 8s ... capped at 30s.
                time.sleep(min(self.backoff_base * (2 ** attempt), 30.0))

        raise RuntimeError(f"LLM failed after {self.max_retries} attempts: {last_err}")
