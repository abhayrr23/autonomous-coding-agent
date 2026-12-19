"""Human approval for actions that change files or run commands."""

from __future__ import annotations

from typing import Any, Callable, Dict, Protocol


class Approver(Protocol):
    def approve(self, tool_name: str, tool_input: Dict[str, Any]) -> bool:
        ...


class DenyApprover:
    """Refuses every action. Used when nobody is available to answer."""

    def approve(self, tool_name: str, tool_input: Dict[str, Any]) -> bool:
        return False


class ConsoleApprover:
    """Asks the person at the terminal before each write or command."""

    def __init__(
        self,
        ask: Callable[[str], str] = input,
        show: Callable[[str], None] = print,
    ) -> None:
        self._ask = ask
        self._show = show

    def approve(self, tool_name: str, tool_input: Dict[str, Any]) -> bool:
        self._show(f"\nThe agent wants to {describe(tool_name, tool_input)}")
        while True:
            try:
                answer = self._ask("Allow? [y/N] ").strip().lower()
            except EOFError:
                return False
            if answer in ("y", "yes"):
                return True
            if answer in ("", "n", "no"):
                return False
            self._show("Please answer y or n.")


def describe(tool_name: str, tool_input: Dict[str, Any]) -> str:
    """Human-readable summary of a tool call for the approval prompt."""
    if tool_name == "run_command":
        return f"run command: {tool_input.get('command', '')}"
    if tool_name == "write_file":
        content = str(tool_input.get("content", ""))
        return f"write {tool_input.get('path', '')} ({len(content)} characters)"
    if tool_name == "edit_file":
        return (
            f"edit {tool_input.get('path', '')}:\n"
            f"--- replace\n{_clip(tool_input.get('old_str', ''))}\n"
            f"+++ with\n{_clip(tool_input.get('new_str', ''))}"
        )
    return f"run {tool_name}"


def _clip(value: Any, limit: int = 400) -> str:
    text = str(value)
    return text if len(text) <= limit else text[:limit] + "\n... (truncated)"
