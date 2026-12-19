"""Model backend. The agent talks to the model only through the LLMClient protocol."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol

from .config import DEFAULT_MODEL
from .errors import LLMError

API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"


@dataclass
class LLMResponse:
    """One model turn. Content blocks stay in Anthropic's wire format."""

    stop_reason: Optional[str]
    content: List[Dict[str, Any]] = field(default_factory=list)

    def text(self) -> str:
        parts = [block.get("text", "") for block in self.content if block.get("type") == "text"]
        return "".join(parts).strip()

    def tool_uses(self) -> List[Dict[str, Any]]:
        return [block for block in self.content if block.get("type") == "tool_use"]


class LLMClient(Protocol):
    def complete(
        self,
        system: str,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
    ) -> LLMResponse:
        ...


class AnthropicClient:
    """Calls the Anthropic Messages API with the standard library only."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        max_tokens: int = 4096,
        timeout: float = 300.0,
        url: str = API_URL,
    ) -> None:
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise LLMError("ANTHROPIC_API_KEY is not set")
        self.api_key = key
        self.model = model
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.url = url

    def complete(
        self,
        system: str,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
    ) -> LLMResponse:
        body = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": messages,
            "tools": tools,
        }
        request = urllib.request.Request(
            self.url,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers={
                "content-type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": ANTHROPIC_VERSION,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise LLMError(f"Anthropic API returned HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise LLMError(f"could not reach the Anthropic API: {exc.reason}") from exc
        except (TimeoutError, json.JSONDecodeError) as exc:
            raise LLMError(f"Anthropic API call failed: {exc}") from exc
        return LLMResponse(stop_reason=payload.get("stop_reason"), content=payload.get("content") or [])
