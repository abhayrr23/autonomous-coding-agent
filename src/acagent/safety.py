"""Guardrails applied to shell commands before they run.

These checks are a last line of defence, not a sandbox. Run the agent inside a
container or virtual machine when the code or the task is not fully trusted.
"""

from __future__ import annotations

import re
from typing import List, Optional, Pattern, Tuple

_BLOCKED: List[Tuple[Pattern[str], str]] = [
    (re.compile(r"\brm\s+-\w*[rR]\w*\s+(/\*?|~/?|\$HOME/?)(\s|$)"), "recursive delete of the root or home directory"),
    (re.compile(r"\bmkfs(\.\w+)?\b"), "creating a filesystem"),
    (re.compile(r"\bdd\b.*\bof=/dev/"), "writing directly to a device"),
    (re.compile(r">\s*/dev/(sd|nvme|disk)"), "writing directly to a disk device"),
    (re.compile(r":\(\)\s*\{\s*:\|:&\s*\}\s*;\s*:"), "fork bomb"),
    (re.compile(r"\b(shutdown|reboot|halt|poweroff)\b"), "shutting down the machine"),
    (re.compile(r"\bsudo\b"), "privilege escalation"),
    (re.compile(r"\bchmod\s+-R\s+\S+\s+/(\s|$)"), "recursive permission change on /"),
]


def check_command(command: str) -> Optional[str]:
    """Return the reason a command must never run, or None if it may run."""
    for pattern, reason in _BLOCKED:
        if pattern.search(command):
            return reason
    return None
