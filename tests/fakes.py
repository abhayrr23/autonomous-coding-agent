"""Test doubles for the model backend."""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

from acagent.llm import LLMResponse


class FakeLLM:
    """Returns scripted responses in order and records every request it receives."""

    def __init__(self, responses: List[LLMResponse]) -> None:
        self._responses = list(responses)
        self.calls: List[Dict[str, Any]] = []

    def complete(self, system, messages, tools):
        self.calls.append({"system": system, "messages": copy.deepcopy(messages), "tools": tools})
        if not self._responses:
            raise AssertionError("FakeLLM has no scripted response left")
        return self._responses.pop(0)


def tool_use(name: str, args: Optional[Dict[str, Any]] = None, call_id: Optional[str] = None) -> Dict[str, Any]:
    return {"type": "tool_use", "id": call_id or f"toolu_{name}", "name": name, "input": args or {}}


def text(content: str) -> Dict[str, Any]:
    return {"type": "text", "text": content}


def reply(*blocks: Dict[str, Any], stop_reason: str = "tool_use") -> LLMResponse:
    return LLMResponse(stop_reason=stop_reason, content=list(blocks))
