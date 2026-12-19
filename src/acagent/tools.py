"""Tools the agent can call. Every file path is confined to the workspace."""

from __future__ import annotations

import itertools
import os
import re
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Union

from .errors import ToolError
from .safety import check_command

MAX_READ_BYTES = 1_000_000
MAX_OUTPUT_CHARS = 10_000
MAX_COMMAND_TIMEOUT = 600
SKIP_DIRS = frozenset(
    {".git", ".aca", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules", ".venv", "venv"}
)

Args = Dict[str, Any]


class Workspace:
    """The one directory the agent may read and write."""

    def __init__(self, root: Union[str, Path]) -> None:
        self.root = Path(root).expanduser().resolve()

    def resolve(self, rel_path: str) -> Path:
        candidate = (self.root / rel_path).resolve()
        if not _is_within(candidate, self.root):
            raise ToolError(f"path '{rel_path}' is outside the workspace")
        return candidate

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()


@dataclass(frozen=True)
class ToolOutcome:
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: Dict[str, Any]
    handler: Callable[[Args], str]

    def schema(self) -> Dict[str, Any]:
        return {"name": self.name, "description": self.description, "input_schema": self.input_schema}


class ToolRegistry:
    def __init__(self, tools: List[Tool]) -> None:
        self._tools: Dict[str, Tool] = {tool.name: tool for tool in tools}

    def tools(self) -> List[Tool]:
        return list(self._tools.values())

    def schemas(self) -> List[Dict[str, Any]]:
        return [tool.schema() for tool in self._tools.values()]

    def run(self, name: str, args: Args) -> ToolOutcome:
        tool = self._tools.get(name)
        if tool is None:
            known = ", ".join(self._tools)
            return ToolOutcome(f"Unknown tool '{name}'. Available tools: {known}.", is_error=True)
        try:
            return ToolOutcome(_truncate(tool.handler(args)))
        except ToolError as exc:
            return ToolOutcome(_truncate(str(exc)), is_error=True)
        except Exception as exc:  # one broken tool must not end the whole run
            return ToolOutcome(f"{name} failed unexpectedly: {exc}", is_error=True)


def build_tools(
    workspace: Workspace,
    *,
    command_timeout: int = 120,
    test_command: Optional[str] = None,
) -> ToolRegistry:
    ws = workspace
    return ToolRegistry([
        Tool(
            name="list_files",
            description="List files in the workspace, skipping .git and dependency folders. Use it first to learn the project layout.",
            input_schema=_schema({
                "path": _prop("string", "Directory relative to the workspace root. Defaults to the root."),
                "max_entries": _prop("integer", "Maximum number of files to list, 1-2000. Defaults to 200."),
            }),
            handler=lambda args: _list_files(ws, args),
        ),
        Tool(
            name="read_file",
            description="Read a UTF-8 text file with line numbers. Use start_line and end_line to read part of a long file.",
            input_schema=_schema({
                "path": _prop("string", "File path relative to the workspace root."),
                "start_line": _prop("integer", "First line to return, 1-based."),
                "end_line": _prop("integer", "Last line to return, inclusive."),
            }, required=["path"]),
            handler=lambda args: _read_file(ws, args),
        ),
        Tool(
            name="write_file",
            description="Create a file or overwrite it completely. Use edit_file for changes to existing files. Parent folders are created automatically.",
            input_schema=_schema({
                "path": _prop("string", "File path relative to the workspace root."),
                "content": _prop("string", "Full file content."),
            }, required=["path", "content"]),
            handler=lambda args: _write_file(ws, args),
        ),
        Tool(
            name="edit_file",
            description="Replace one exact occurrence of old_str with new_str in an existing file. old_str must match exactly once, including whitespace. Read the file first.",
            input_schema=_schema({
                "path": _prop("string", "File path relative to the workspace root."),
                "old_str": _prop("string", "Exact text to replace. Include enough surrounding lines to make it unique."),
                "new_str": _prop("string", "Replacement text. May be empty to delete old_str."),
            }, required=["path", "old_str", "new_str"]),
            handler=lambda args: _edit_file(ws, args),
        ),
        Tool(
            name="search_text",
            description="Search file contents with a regular expression. Returns matching lines as file:line: text.",
            input_schema=_schema({
                "pattern": _prop("string", "Python regular expression."),
                "path": _prop("string", "Directory or file to search. Defaults to the root."),
                "max_results": _prop("integer", "Maximum matches to return, 1-500. Defaults to 100."),
            }, required=["pattern"]),
            handler=lambda args: _search_text(ws, args),
        ),
        Tool(
            name="run_command",
            description="Run a shell command with the workspace as the working directory. A non-zero exit code is reported as an error.",
            input_schema=_schema({
                "command": _prop("string", "Shell command to run."),
                "timeout": _prop("integer", f"Seconds before the command is killed, 1-{MAX_COMMAND_TIMEOUT}."),
            }, required=["command"]),
            handler=lambda args: _run_command(ws, args, command_timeout),
        ),
        Tool(
            name="run_tests",
            description="Run the project's configured test command and return its output. Use it to verify your changes.",
            input_schema=_schema({}),
            handler=lambda args: _run_tests(ws, test_command, command_timeout),
        ),
        Tool(
            name="finish",
            description="Call when the task is complete and verified, or when it is blocked. Summarize what changed, which files, and the test result.",
            input_schema=_schema({
                "summary": _prop("string", "Short summary of the result."),
            }, required=["summary"]),
            handler=lambda args: "Task marked complete.",
        ),
    ])


# --- handlers -----------------------------------------------------------------

def _list_files(ws: Workspace, args: Args) -> str:
    base = ws.resolve(_str_or(args, "path", "."))
    if not base.exists():
        raise ToolError(f"'{ws.rel(base)}' does not exist")
    limit = _int_or(args, "max_entries", 200, 1, 2000)
    found = list(itertools.islice(_iter_files(ws, base), limit + 1))
    lines = [ws.rel(path) for path in found[:limit]]
    if len(found) > limit:
        lines.append(f"... more than {limit} files; list a narrower path")
    return "\n".join(lines) if lines else "(no files)"


def _read_file(ws: Workspace, args: Args) -> str:
    path = ws.resolve(_str(args, "path"))
    rel = ws.rel(path)
    if not path.is_file():
        raise ToolError(f"'{rel}' is not a file")
    if path.stat().st_size > MAX_READ_BYTES:
        raise ToolError(f"'{rel}' is larger than {MAX_READ_BYTES} bytes; use search_text to find what you need")
    lines = _read_text(path, rel).splitlines()
    if not lines:
        return f"{rel} (empty file)"
    start = _int_or(args, "start_line", 1, 1, 10**9)
    end = min(_int_or(args, "end_line", len(lines), 1, 10**9), len(lines))
    if start > end:
        return f"{rel} ({len(lines)} lines; requested range is empty)"
    body = "\n".join(f"{number:>6}\t{lines[number - 1]}" for number in range(start, end + 1))
    return f"{rel} ({len(lines)} lines)\n{body}"


def _write_file(ws: Workspace, args: Args) -> str:
    path = ws.resolve(_str(args, "path"))
    content = _str(args, "content", allow_empty=True)
    rel = ws.rel(path)
    _ensure_writable(ws, path)
    if path.is_dir():
        raise ToolError(f"'{rel}' is a directory")
    existed = path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    _write(path, content)
    verb = "Overwrote" if existed else "Created"
    return f"{verb} {rel} ({len(content.encode('utf-8'))} bytes)"


def _edit_file(ws: Workspace, args: Args) -> str:
    path = ws.resolve(_str(args, "path"))
    rel = ws.rel(path)
    old = _str(args, "old_str")
    new = _str(args, "new_str", allow_empty=True)
    _ensure_writable(ws, path)
    if not path.is_file():
        raise ToolError(f"'{rel}' is not a file")
    text = _read_text(path, rel)
    count = text.count(old)
    if count == 0:
        raise ToolError(
            f"old_str was not found in '{rel}'. Read the file again and copy the text exactly, including whitespace."
        )
    if count > 1:
        raise ToolError(f"old_str matches {count} places in '{rel}'. Include more surrounding lines so it matches once.")
    _write(path, text.replace(old, new, 1))
    return f"Edited {rel}: replaced 1 occurrence"


def _search_text(ws: Workspace, args: Args) -> str:
    pattern = _str(args, "pattern")
    try:
        regex = re.compile(pattern)
    except re.error as exc:
        raise ToolError(f"invalid regular expression: {exc}") from exc
    base = ws.resolve(_str_or(args, "path", "."))
    limit = _int_or(args, "max_results", 100, 1, 500)
    hits: List[str] = []
    for path in _iter_files(ws, base):
        if path.stat().st_size > MAX_READ_BYTES:
            continue
        try:
            text = _read(path)
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if regex.search(line):
                hits.append(f"{ws.rel(path)}:{number}: {line.strip()[:200]}")
                if len(hits) >= limit:
                    return "\n".join(hits) + f"\n... stopped at {limit} matches"
    return "\n".join(hits) if hits else "No matches."


def _run_command(ws: Workspace, args: Args, default_timeout: int) -> str:
    command = _str(args, "command")
    reason = check_command(command)
    if reason is not None:
        raise ToolError(f"command refused: {reason}. Choose a safer way to do this.")
    timeout = _int_or(args, "timeout", default_timeout, 1, MAX_COMMAND_TIMEOUT)
    return _execute(command, ws.root, timeout)


def _run_tests(ws: Workspace, test_command: Optional[str], timeout: int) -> str:
    if not test_command:
        raise ToolError("no test command is configured; ask the user to pass --test-command")
    return _execute(test_command, ws.root, timeout)


# --- helpers ------------------------------------------------------------------

def _execute(command: str, cwd: Path, timeout: int) -> str:
    proc = subprocess.Popen(
        command,
        shell=True,
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        stdout, stderr = proc.communicate()
        raise ToolError(f"command timed out after {timeout}s and was killed\n{_report('timeout', stdout, stderr)}")
    report = _report(proc.returncode, stdout, stderr)
    if proc.returncode != 0:
        raise ToolError(report)
    return report


def _report(returncode: Any, stdout: str, stderr: str) -> str:
    return f"exit code: {returncode}\n--- stdout ---\n{stdout}\n--- stderr ---\n{stderr}"


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except ProcessLookupError:
        pass


def _ensure_writable(ws: Workspace, path: Path) -> None:
    if ".git" in path.relative_to(ws.root).parts:
        raise ToolError("refusing to modify files inside .git")


def _iter_files(ws: Workspace, base: Path) -> Iterator[Path]:
    """Yield regular files under base, skipping VCS and cache folders and links that leave the workspace."""
    if base.is_file():
        yield base
        return
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(name for name in dirnames if name not in SKIP_DIRS)
        for name in sorted(filenames):
            path = Path(dirpath, name)
            if path.is_file() and _is_within(path.resolve(), ws.root):
                yield path


def _is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _read(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def _read_text(path: Path, rel: str) -> str:
    try:
        return _read(path)
    except UnicodeDecodeError as exc:
        raise ToolError(f"'{rel}' is not UTF-8 text") from exc


def _write(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _str(args: Args, key: str, *, allow_empty: bool = False) -> str:
    value = args.get(key)
    if not isinstance(value, str):
        raise ToolError(f"argument '{key}' is required and must be a string")
    if not allow_empty and not value.strip():
        raise ToolError(f"argument '{key}' must not be empty")
    return value


def _str_or(args: Args, key: str, default: str) -> str:
    value = args.get(key, default)
    if not isinstance(value, str):
        raise ToolError(f"argument '{key}' must be a string")
    return value


def _opt_int(args: Args, key: str) -> Optional[int]:
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolError(f"argument '{key}' must be an integer")
    return value


def _int_or(args: Args, key: str, default: int, low: int, high: int) -> int:
    value = _opt_int(args, key)
    if value is None:
        return default
    return max(low, min(value, high))


def _truncate(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    omitted = len(text) - MAX_OUTPUT_CHARS
    return text[:MAX_OUTPUT_CHARS] + f"\n... [{omitted} characters omitted]"


def _schema(properties: Dict[str, Any], required: Optional[List[str]] = None) -> Dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or []}


def _prop(kind: str, description: str) -> Dict[str, Any]:
    return {"type": kind, "description": description}
