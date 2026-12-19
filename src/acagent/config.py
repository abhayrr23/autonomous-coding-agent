"""Settings for a single agent run."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

DEFAULT_MODEL = os.environ.get("ACA_MODEL", "claude-sonnet-5-5")


@dataclass
class AgentConfig:
    workspace: Path = Path(".")
    model: str = DEFAULT_MODEL
    max_steps: int = 25
    max_tokens: int = 4096
    command_timeout: int = 120
    test_command: Optional[str] = None
    auto_approve: bool = False
    trace: bool = True

    def __post_init__(self) -> None:
        self.workspace = Path(self.workspace).expanduser().resolve()
        if self.max_steps < 1:
            raise ValueError("max-steps must be at least 1")
        if self.max_tokens < 1:
            raise ValueError("max-tokens must be at least 1")
        if self.command_timeout < 1:
            raise ValueError("command-timeout must be at least 1 second")

    @property
    def trace_path(self) -> Path:
        return self.workspace / ".aca" / "trace.jsonl"
