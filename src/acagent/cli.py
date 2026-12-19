"""Command-line entry point: `aca run "task"` and `aca tools`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import __version__
from .agent import Agent
from .approval import ConsoleApprover
from .config import DEFAULT_MODEL, AgentConfig
from .errors import LLMError
from .llm import AnthropicClient, LLMClient
from .tools import Workspace, build_tools

EXIT_FINISHED = 0
EXIT_NOT_FINISHED = 1
EXIT_USAGE = 2
EXIT_BACKEND_ERROR = 3
EXIT_INTERRUPTED = 130


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aca",
        description="Autonomous coding agent that works inside a project folder.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="run the agent on a task")
    run.add_argument("task", help="what to do, in plain language; use '-' to read the task from stdin")
    run.add_argument(
        "-w", "--workspace", default=".",
        help="project folder the agent may work in (default: current directory)",
    )
    run.add_argument("--model", default=DEFAULT_MODEL, help=f"model name (default: {DEFAULT_MODEL}, or $ACA_MODEL)")
    run.add_argument("--max-steps", type=int, default=25, help="maximum model turns (default: 25)")
    run.add_argument("--max-tokens", type=int, default=4096, help="maximum tokens per model reply (default: 4096)")
    run.add_argument("--test-command", help="command that runs the project's tests, e.g. 'pytest -q'")
    run.add_argument(
        "--command-timeout", type=int, default=120,
        help="seconds before a command is killed (default: 120)",
    )
    run.add_argument(
        "--auto-approve", action="store_true",
        help="do not ask before writing files or running commands",
    )
    run.add_argument("--no-trace", action="store_true", help="do not write .aca/trace.jsonl")

    commands.add_parser("tools", help="list the tools available to the agent")
    return parser


def main(argv: Optional[Sequence[str]] = None, llm: Optional[LLMClient] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "tools":
        return _list_tools()
    return _run(args, llm)


def _list_tools() -> int:
    registry = build_tools(Workspace(Path.cwd()))
    for tool in registry.tools():
        print(f"{tool.name}\n    {tool.description}")
    return EXIT_FINISHED


def _run(args: argparse.Namespace, llm: Optional[LLMClient]) -> int:
    task = sys.stdin.read() if args.task == "-" else args.task
    if not task.strip():
        return _usage_error("the task is empty")
    try:
        config = AgentConfig(
            workspace=Path(args.workspace),
            model=args.model,
            max_steps=args.max_steps,
            max_tokens=args.max_tokens,
            command_timeout=args.command_timeout,
            test_command=args.test_command,
            auto_approve=args.auto_approve,
            trace=not args.no_trace,
        )
    except ValueError as exc:
        return _usage_error(str(exc))
    if not config.workspace.is_dir():
        return _usage_error(f"workspace '{config.workspace}' is not a directory")
    if llm is None:
        try:
            llm = AnthropicClient(model=config.model, max_tokens=config.max_tokens)
        except LLMError as exc:
            return _usage_error(str(exc))

    tools = build_tools(
        Workspace(config.workspace),
        command_timeout=config.command_timeout,
        test_command=config.test_command,
    )
    agent = Agent(llm, tools, config, approver=ConsoleApprover(), progress=_show_progress)
    try:
        result = agent.run(task)
    except LLMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_BACKEND_ERROR
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return EXIT_INTERRUPTED

    print(f"\nstatus: {result.status} (steps: {result.steps})")
    print(result.summary)
    if config.trace:
        print(f"trace: {config.trace_path}")
    return EXIT_FINISHED if result.success else EXIT_NOT_FINISHED


def _show_progress(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def _usage_error(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return EXIT_USAGE
